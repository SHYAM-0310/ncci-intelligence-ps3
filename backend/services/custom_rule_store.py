"""ACID SQLite persistence store for Smart Rule Editor custom rules (Stage 10B).

Design guarantees:
- Uses Python stdlib `sqlite3` (zero new dependencies).
- SQLite WAL mode (`PRAGMA journal_mode=WAL`) for safe concurrent readers alongside
  serialized writers; foreign keys enabled on every connection (`PRAGMA foreign_keys=ON`).
- Parameterized SQL exclusively.
- Append-only immutability enforced on `custom_rule_versions` and
  `custom_rule_audit_log` via SQLite BEFORE UPDATE / BEFORE DELETE triggers.
- Multi-step writes execute inside explicit transactions with automatic rollback.
- Never modifies or interacts with official CMS PTP/MUE Parquet tables or manifests.
- Never leaks raw database filesystem paths or SQL internals in raised exceptions.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleAuditEvent,
    CustomRuleDraft,
    CustomRuleStatus,
    CustomRuleType,
    CustomRuleVersionRecord,
    canonical_json_dumps,
    compute_payload_sha256,
    deserialize_payload,
    utc_now_iso,
)

DEFAULT_CUSTOM_RULES_DB = (
    Path(__file__).resolve().parent.parent.parent
    / "datasets"
    / "processed"
    / "custom_rules"
    / "custom_rules.db"
)


class CustomRuleStoreError(RuntimeError):
    """Base user-safe exception for custom-rule persistence errors."""


class RuleNotFoundError(CustomRuleStoreError):
    """Raised when a logical custom rule key does not exist."""


class VersionNotFoundError(CustomRuleStoreError):
    """Raised when a requested immutable version identifier does not exist."""


class DuplicateVersionError(CustomRuleStoreError):
    """Raised when attempting to insert an existing rule_key or version_id."""


class IntegrityVerificationError(CustomRuleStoreError):
    """Raised when a stored payload fails SHA-256 verification."""


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS custom_rules (
    rule_key            TEXT PRIMARY KEY,
    rule_type           TEXT NOT NULL CHECK (rule_type IN ('PTP_CUSTOM', 'MUE_CUSTOM')),
    created_at_utc      TEXT NOT NULL,
    current_version_id  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS custom_rule_versions (
    version_id          TEXT PRIMARY KEY,
    rule_key            TEXT NOT NULL,
    parent_version_id   TEXT,
    version_number      INTEGER NOT NULL CHECK (version_number >= 1),
    rule_type           TEXT NOT NULL CHECK (rule_type IN ('PTP_CUSTOM', 'MUE_CUSTOM')),
    status              TEXT NOT NULL CHECK (
                            status IN (
                                'DRAFT', 'VALIDATED', 'SIMULATED',
                                'APPROVED', 'PUBLISHED', 'ROLLED_BACK', 'REJECTED'
                            )
                        ),
    author              TEXT NOT NULL,
    created_at_utc      TEXT NOT NULL,
    quarter             TEXT NOT NULL,
    category            TEXT NOT NULL,
    payload_json        TEXT NOT NULL,
    plain_language_text TEXT,
    change_note         TEXT,
    payload_sha256      TEXT NOT NULL,
    provenance          TEXT NOT NULL DEFAULT 'custom_user_authored',
    FOREIGN KEY (rule_key) REFERENCES custom_rules (rule_key) ON DELETE RESTRICT,
    FOREIGN KEY (parent_version_id) REFERENCES custom_rule_versions (version_id) ON DELETE RESTRICT,
    UNIQUE (rule_key, version_number)
);

CREATE INDEX IF NOT EXISTS idx_crv_rule_key ON custom_rule_versions (rule_key);
CREATE INDEX IF NOT EXISTS idx_crv_filters ON custom_rule_versions (status, rule_type, quarter, category);

CREATE TABLE IF NOT EXISTS custom_rule_audit_log (
    event_id        TEXT PRIMARY KEY,
    rule_key        TEXT NOT NULL,
    version_id      TEXT,
    event_type      TEXT NOT NULL,
    actor           TEXT NOT NULL,
    timestamp_utc   TEXT NOT NULL,
    details_json    TEXT NOT NULL,
    FOREIGN KEY (rule_key) REFERENCES custom_rules (rule_key) ON DELETE RESTRICT,
    FOREIGN KEY (version_id) REFERENCES custom_rule_versions (version_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_cral_rule_key ON custom_rule_audit_log (rule_key, timestamp_utc);

CREATE TABLE IF NOT EXISTS published_custom_snapshots (
    snapshot_id         TEXT PRIMARY KEY,
    quarter             TEXT NOT NULL,
    version_ids_json    TEXT NOT NULL,
    created_at_utc      TEXT NOT NULL,
    metadata_json       TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS trg_versions_no_update
BEFORE UPDATE ON custom_rule_versions
BEGIN
    SELECT RAISE(ABORT, 'custom_rule_versions is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_versions_no_delete
BEFORE DELETE ON custom_rule_versions
BEGIN
    SELECT RAISE(ABORT, 'custom_rule_versions is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
BEFORE UPDATE ON custom_rule_audit_log
BEGIN
    SELECT RAISE(ABORT, 'custom_rule_audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
BEFORE DELETE ON custom_rule_audit_log
BEGIN
    SELECT RAISE(ABORT, 'custom_rule_audit_log is append-only');
END;
"""


def _resolve_db_path(db_path: Path | str | None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env_val = os.getenv("EXL_CUSTOM_RULES_DB", "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_CUSTOM_RULES_DB


def _row_to_version(row: sqlite3.Row) -> CustomRuleVersionRecord:
    rule_type = CustomRuleType(row["rule_type"])
    payload_json = str(row["payload_json"])
    payload = deserialize_payload(rule_type, payload_json)
    return CustomRuleVersionRecord(
        version_id=str(row["version_id"]),
        rule_key=str(row["rule_key"]),
        parent_version_id=str(row["parent_version_id"]) if row["parent_version_id"] is not None else None,
        version_number=int(row["version_number"]),
        rule_type=rule_type,
        status=CustomRuleStatus(row["status"]),
        author=str(row["author"]),
        created_at_utc=str(row["created_at_utc"]),
        quarter=str(row["quarter"]),
        category=str(row["category"]),
        payload=payload,
        payload_json=payload_json,
        plain_language_text=str(row["plain_language_text"]) if row["plain_language_text"] is not None else None,
        change_note=str(row["change_note"]) if row["change_note"] is not None else None,
        payload_sha256=str(row["payload_sha256"]),
        provenance=str(row["provenance"]),
    )


def _row_to_audit(row: sqlite3.Row) -> CustomRuleAuditEvent:
    details_raw = json.loads(row["details_json"])
    if not isinstance(details_raw, dict):
        details_raw = {}
    return CustomRuleAuditEvent(
        event_id=str(row["event_id"]),
        rule_key=str(row["rule_key"]),
        version_id=str(row["version_id"]) if row["version_id"] is not None else None,
        event_type=str(row["event_type"]),
        actor=str(row["actor"]),
        timestamp_utc=str(row["timestamp_utc"]),
        details=details_raw,
    )


class CustomRuleStore:
    """Thread-safe, append-only SQLite store for user-authored custom rules."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._db_path = _resolve_db_path(db_path)
        self._write_lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._write_lock:
            try:
                with self._connection() as conn:
                    conn.executescript(_SCHEMA_SQL)
            except sqlite3.Error as exc:
                raise CustomRuleStoreError("Failed to initialize custom rules database schema.") from exc

    def create_rule(
        self,
        draft: CustomRuleDraft,
        *,
        rule_key: str | None = None,
        version_id: str | None = None,
        audit_actor: str | None = None,
    ) -> CustomRuleVersionRecord:
        """Atomically create a new logical custom rule, its first DRAFT version, and audit event."""
        resolved_key = rule_key or f"CR-{uuid.uuid4().hex[:10].upper()}"
        resolved_ver = version_id or f"VER-{uuid.uuid4().hex[:12].upper()}"
        now_utc = utc_now_iso()
        payload_json = draft.to_canonical_json()
        sha256 = compute_payload_sha256(payload_json)
        actor = audit_actor or draft.author
        event_id = f"AUD-{uuid.uuid4().hex[:12].upper()}"

        # Construct record before write so identifier/field validation fails fast
        record = CustomRuleVersionRecord(
            version_id=resolved_ver,
            rule_key=resolved_key,
            parent_version_id=None,
            version_number=1,
            rule_type=draft.rule_type,
            status=CustomRuleStatus.DRAFT,
            author=draft.author,
            created_at_utc=now_utc,
            quarter=draft.payload.quarter,
            category=draft.payload.category,
            payload=draft.payload,
            payload_json=payload_json,
            plain_language_text=draft.plain_language_text,
            change_note=draft.change_note,
            payload_sha256=sha256,
            provenance=CUSTOM_RULE_PROVENANCE,
        )

        details_json = canonical_json_dumps({
            "rule_type": record.rule_type.value,
            "version_number": 1,
            "status": record.status.value,
            "quarter": record.quarter,
            "category": record.category,
            "payload_sha256": sha256,
        })

        with self._write_lock:
            try:
                with self._connection() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        conn.execute(
                            """
                            INSERT INTO custom_rules (rule_key, rule_type, created_at_utc, current_version_id)
                            VALUES (?, ?, ?, ?)
                            """,
                            (record.rule_key, record.rule_type.value, now_utc, record.version_id),
                        )
                        conn.execute(
                            """
                            INSERT INTO custom_rule_versions (
                                version_id, rule_key, parent_version_id, version_number,
                                rule_type, status, author, created_at_utc, quarter, category,
                                payload_json, plain_language_text, change_note, payload_sha256, provenance
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                record.version_id,
                                record.rule_key,
                                None,
                                1,
                                record.rule_type.value,
                                record.status.value,
                                record.author,
                                now_utc,
                                record.quarter,
                                record.category,
                                record.payload_json,
                                record.plain_language_text,
                                record.change_note,
                                record.payload_sha256,
                                record.provenance,
                            ),
                        )
                        conn.execute(
                            """
                            INSERT INTO custom_rule_audit_log (
                                event_id, rule_key, version_id, event_type, actor, timestamp_utc, details_json
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (event_id, record.rule_key, record.version_id, "RULE_CREATED", actor, now_utc, details_json),
                        )
                        conn.execute("COMMIT")
                    except Exception:
                        conn.execute("ROLLBACK")
                        raise
            except sqlite3.IntegrityError as exc:
                raise DuplicateVersionError(
                    f"Rule key {resolved_key!r} or version ID {resolved_ver!r} already exists."
                ) from exc
            except sqlite3.Error as exc:
                raise CustomRuleStoreError("Database error while creating custom rule.") from exc

        return record

    def create_new_version(
        self,
        rule_key: str,
        parent_version_id: str,
        draft: CustomRuleDraft,
        *,
        version_id: str | None = None,
        status: CustomRuleStatus = CustomRuleStatus.DRAFT,
        audit_actor: str | None = None,
    ) -> CustomRuleVersionRecord:
        """Append a new immutable version linked to an existing parent version."""
        resolved_ver = version_id or f"VER-{uuid.uuid4().hex[:12].upper()}"
        now_utc = utc_now_iso()
        payload_json = draft.to_canonical_json()
        sha256 = compute_payload_sha256(payload_json)
        actor = audit_actor or draft.author
        event_id = f"AUD-{uuid.uuid4().hex[:12].upper()}"

        with self._write_lock:
            try:
                with self._connection() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        rule_row = conn.execute(
                            "SELECT rule_key, rule_type FROM custom_rules WHERE rule_key = ?",
                            (rule_key,),
                        ).fetchone()
                        if rule_row is None:
                            raise RuleNotFoundError(f"Custom rule {rule_key!r} was not found.")
                        if rule_row["rule_type"] != draft.rule_type.value:
                            raise CustomRuleStoreError(
                                f"Cannot change rule_type of {rule_key!r} from "
                                f"{rule_row['rule_type']!r} to {draft.rule_type.value!r}."
                            )

                        parent_row = conn.execute(
                            """
                            SELECT version_id FROM custom_rule_versions
                            WHERE rule_key = ? AND version_id = ?
                            """,
                            (rule_key, parent_version_id),
                        ).fetchone()
                        if parent_row is None:
                            raise VersionNotFoundError(
                                f"Parent version {parent_version_id!r} not found for rule {rule_key!r}."
                            )

                        max_num_row = conn.execute(
                            "SELECT COALESCE(MAX(version_number), 0) AS max_num FROM custom_rule_versions WHERE rule_key = ?",
                            (rule_key,),
                        ).fetchone()
                        next_num = int(max_num_row["max_num"]) + 1

                        record = CustomRuleVersionRecord(
                            version_id=resolved_ver,
                            rule_key=rule_key,
                            parent_version_id=parent_version_id,
                            version_number=next_num,
                            rule_type=draft.rule_type,
                            status=status,
                            author=draft.author,
                            created_at_utc=now_utc,
                            quarter=draft.payload.quarter,
                            category=draft.payload.category,
                            payload=draft.payload,
                            payload_json=payload_json,
                            plain_language_text=draft.plain_language_text,
                            change_note=draft.change_note,
                            payload_sha256=sha256,
                            provenance=CUSTOM_RULE_PROVENANCE,
                        )

                        conn.execute(
                            """
                            INSERT INTO custom_rule_versions (
                                version_id, rule_key, parent_version_id, version_number,
                                rule_type, status, author, created_at_utc, quarter, category,
                                payload_json, plain_language_text, change_note, payload_sha256, provenance
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                record.version_id,
                                record.rule_key,
                                record.parent_version_id,
                                record.version_number,
                                record.rule_type.value,
                                record.status.value,
                                record.author,
                                now_utc,
                                record.quarter,
                                record.category,
                                record.payload_json,
                                record.plain_language_text,
                                record.change_note,
                                record.payload_sha256,
                                record.provenance,
                            ),
                        )
                        conn.execute(
                            "UPDATE custom_rules SET current_version_id = ? WHERE rule_key = ?",
                            (record.version_id, rule_key),
                        )
                        details_json = canonical_json_dumps({
                            "parent_version_id": parent_version_id,
                            "version_number": next_num,
                            "status": status.value,
                            "payload_sha256": sha256,
                        })
                        conn.execute(
                            """
                            INSERT INTO custom_rule_audit_log (
                                event_id, rule_key, version_id, event_type, actor, timestamp_utc, details_json
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (event_id, rule_key, record.version_id, "VERSION_CREATED", actor, now_utc, details_json),
                        )
                        conn.execute("COMMIT")
                    except Exception:
                        conn.execute("ROLLBACK")
                        raise
            except (RuleNotFoundError, VersionNotFoundError, CustomRuleStoreError):
                raise
            except sqlite3.IntegrityError as exc:
                raise DuplicateVersionError(
                    f"Version ID {resolved_ver!r} already exists."
                ) from exc
            except sqlite3.Error as exc:
                raise CustomRuleStoreError("Database error while appending custom rule version.") from exc

        return record

    def get_rule(self, rule_key: str) -> dict[str, Any]:
        """Return logical rule metadata together with its current immutable version record."""
        try:
            with self._connection() as conn:
                rule_row = conn.execute(
                    "SELECT rule_key, rule_type, created_at_utc, current_version_id FROM custom_rules WHERE rule_key = ?",
                    (rule_key,),
                ).fetchone()
                if rule_row is None:
                    raise RuleNotFoundError(f"Custom rule {rule_key!r} was not found.")
                ver_row = conn.execute(
                    "SELECT * FROM custom_rule_versions WHERE rule_key = ? AND version_id = ?",
                    (rule_key, rule_row["current_version_id"]),
                ).fetchone()
                if ver_row is None:
                    raise VersionNotFoundError(
                        f"Current version for rule {rule_key!r} could not be loaded."
                    )
                return {
                    "rule_key": str(rule_row["rule_key"]),
                    "rule_type": str(rule_row["rule_type"]),
                    "created_at_utc": str(rule_row["created_at_utc"]),
                    "current_version": _row_to_version(ver_row),
                }
        except (RuleNotFoundError, VersionNotFoundError):
            raise
        except sqlite3.Error as exc:
            raise CustomRuleStoreError("Database error while retrieving custom rule.") from exc

    def get_version(self, rule_key: str, version_id: str) -> CustomRuleVersionRecord:
        """Retrieve a specific immutable version record."""
        try:
            with self._connection() as conn:
                row = conn.execute(
                    "SELECT * FROM custom_rule_versions WHERE rule_key = ? AND version_id = ?",
                    (rule_key, version_id),
                ).fetchone()
                if row is None:
                    raise VersionNotFoundError(
                        f"Version {version_id!r} not found for rule {rule_key!r}."
                    )
                return _row_to_version(row)
        except VersionNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise CustomRuleStoreError("Database error while retrieving rule version.") from exc

    def list_rules(
        self,
        *,
        status: CustomRuleStatus | None = None,
        rule_type: CustomRuleType | None = None,
        quarter: str | None = None,
        category: str | None = None,
    ) -> list[CustomRuleVersionRecord]:
        """List current versions across custom rules with optional parameterized filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            clauses.append("v.status = ?")
            params.append(status.value)
        if rule_type is not None:
            clauses.append("v.rule_type = ?")
            params.append(rule_type.value)
        if quarter is not None:
            clauses.append("v.quarter = ?")
            params.append(quarter)
        if category is not None:
            clauses.append("v.category = ?")
            params.append(category)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT v.*
            FROM custom_rules r
            JOIN custom_rule_versions v
              ON r.rule_key = v.rule_key AND r.current_version_id = v.version_id
            {where_sql}
            ORDER BY v.created_at_utc DESC, v.rule_key ASC
        """
        try:
            with self._connection() as conn:
                rows = conn.execute(sql, tuple(params)).fetchall()
                return [_row_to_version(row) for row in rows]
        except sqlite3.Error as exc:
            raise CustomRuleStoreError("Database error while listing custom rules.") from exc

    def get_version_history(self, rule_key: str) -> list[CustomRuleVersionRecord]:
        """Return all immutable versions for a logical rule ordered by version_number ASC."""
        try:
            with self._connection() as conn:
                exists = conn.execute(
                    "SELECT 1 FROM custom_rules WHERE rule_key = ?",
                    (rule_key,),
                ).fetchone()
                if exists is None:
                    raise RuleNotFoundError(f"Custom rule {rule_key!r} was not found.")
                rows = conn.execute(
                    """
                    SELECT * FROM custom_rule_versions
                    WHERE rule_key = ?
                    ORDER BY version_number ASC
                    """,
                    (rule_key,),
                ).fetchall()
                return [_row_to_version(row) for row in rows]
        except RuleNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise CustomRuleStoreError("Database error while retrieving version history.") from exc

    def append_audit_event(
        self,
        rule_key: str,
        event_type: str,
        actor: str,
        *,
        version_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> CustomRuleAuditEvent:
        """Append one immutable audit record linked to an existing rule (and optional version)."""
        event_id = f"AUD-{uuid.uuid4().hex[:12].upper()}"
        now_utc = utc_now_iso()
        details_dict = dict(details) if details is not None else {}
        details_json = canonical_json_dumps(details_dict)
        event = CustomRuleAuditEvent(
            event_id=event_id,
            rule_key=rule_key,
            version_id=version_id,
            event_type=event_type,
            actor=actor,
            timestamp_utc=now_utc,
            details=details_dict,
        )

        with self._write_lock:
            try:
                with self._connection() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        if conn.execute(
                            "SELECT 1 FROM custom_rules WHERE rule_key = ?", (rule_key,)
                        ).fetchone() is None:
                            raise RuleNotFoundError(f"Custom rule {rule_key!r} was not found.")
                        if version_id is not None and conn.execute(
                            "SELECT 1 FROM custom_rule_versions WHERE rule_key = ? AND version_id = ?",
                            (rule_key, version_id),
                        ).fetchone() is None:
                            raise VersionNotFoundError(
                                f"Version {version_id!r} not found for rule {rule_key!r}."
                            )
                        conn.execute(
                            """
                            INSERT INTO custom_rule_audit_log (
                                event_id, rule_key, version_id, event_type, actor, timestamp_utc, details_json
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (event_id, rule_key, version_id, event_type, actor, now_utc, details_json),
                        )
                        conn.execute("COMMIT")
                    except Exception:
                        conn.execute("ROLLBACK")
                        raise
            except (RuleNotFoundError, VersionNotFoundError):
                raise
            except sqlite3.Error as exc:
                raise CustomRuleStoreError("Database error while appending audit event.") from exc

        return event

    def get_audit_history(self, rule_key: str) -> list[CustomRuleAuditEvent]:
        """Return all audit events for a logical rule ordered chronologically."""
        try:
            with self._connection() as conn:
                if conn.execute(
                    "SELECT 1 FROM custom_rules WHERE rule_key = ?", (rule_key,)
                ).fetchone() is None:
                    raise RuleNotFoundError(f"Custom rule {rule_key!r} was not found.")
                rows = conn.execute(
                    """
                    SELECT * FROM custom_rule_audit_log
                    WHERE rule_key = ?
                    ORDER BY timestamp_utc ASC, event_id ASC
                    """,
                    (rule_key,),
                ).fetchall()
                return [_row_to_audit(row) for row in rows]
        except RuleNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise CustomRuleStoreError("Database error while retrieving audit history.") from exc

    def verify_version_integrity(self, rule_key: str, version_id: str) -> bool:
        """Recompute SHA-256 over canonical stored payload and verify against recorded digest."""
        record = self.get_version(rule_key, version_id)
        if not record.verify_sha256():
            raise IntegrityVerificationError(
                f"SHA-256 mismatch detected for rule {rule_key!r} version {version_id!r}."
            )
        return True

    def save_published_snapshot(
        self,
        *,
        snapshot_id: str,
        quarter: str,
        version_refs: list[dict[str, str]],
        created_at_utc: str,
        metadata: dict[str, Any],
    ) -> None:
        """Append immutable published overlay snapshot metadata to `published_custom_snapshots`."""
        version_ids_json = json.dumps(version_refs, sort_keys=True, separators=(",", ":"))
        meta_json = canonical_json_dumps(metadata)
        with self._write_lock:
            try:
                with self._connection() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        conn.execute(
                            """
                            INSERT INTO published_custom_snapshots (
                                snapshot_id, quarter, version_ids_json, created_at_utc, metadata_json
                            )
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (snapshot_id, quarter, version_ids_json, created_at_utc, meta_json),
                        )
                        conn.execute("COMMIT")
                    except Exception:
                        conn.execute("ROLLBACK")
                        raise
            except sqlite3.IntegrityError as exc:
                raise DuplicateVersionError(
                    f"Published snapshot {snapshot_id!r} already exists."
                ) from exc
            except sqlite3.Error as exc:
                raise CustomRuleStoreError(
                    "Database error while saving published custom snapshot."
                ) from exc

    def get_published_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        """Retrieve one persisted published overlay snapshot record by snapshot_id."""
        try:
            with self._connection() as conn:
                row = conn.execute(
                    """
                    SELECT snapshot_id, quarter, version_ids_json, created_at_utc, metadata_json
                    FROM published_custom_snapshots
                    WHERE snapshot_id = ?
                    """,
                    (snapshot_id,),
                ).fetchone()
                if row is None:
                    return None
                return {
                    "snapshot_id": str(row["snapshot_id"]),
                    "quarter": str(row["quarter"]),
                    "version_refs": json.loads(row["version_ids_json"]),
                    "created_at_utc": str(row["created_at_utc"]),
                    "metadata": json.loads(row["metadata_json"]),
                }
        except sqlite3.Error as exc:
            raise CustomRuleStoreError(
                "Database error while retrieving published custom snapshot."
            ) from exc

    def list_published_snapshots(self) -> list[dict[str, Any]]:
        """List all persisted published overlay snapshots in append order."""
        try:
            with self._connection() as conn:
                rows = conn.execute(
                    """
                    SELECT snapshot_id, quarter, version_ids_json, created_at_utc, metadata_json
                    FROM published_custom_snapshots
                    ORDER BY rowid ASC
                    """
                ).fetchall()
                return [
                    {
                        "snapshot_id": str(row["snapshot_id"]),
                        "quarter": str(row["quarter"]),
                        "version_refs": json.loads(row["version_ids_json"]),
                        "created_at_utc": str(row["created_at_utc"]),
                        "metadata": json.loads(row["metadata_json"]),
                    }
                    for row in rows
                ]
        except sqlite3.Error as exc:
            raise CustomRuleStoreError(
                "Database error while listing published custom snapshots."
            ) from exc
