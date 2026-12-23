"""Unit tests for Stage 10B custom-rule models and SQLite persistence store."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend.models.custom_rule_models import (
    CUSTOM_RULE_PROVENANCE,
    CustomRuleDraft,
    CustomRuleStatus,
    CustomRuleType,
    MUECustomPayload,
    PTPCustomPayload,
)
from backend.services.custom_rule_store import (
    CustomRuleStore,
    CustomRuleStoreError,
    DuplicateVersionError,
    IntegrityVerificationError,
    RuleNotFoundError,
    VersionNotFoundError,
)


def _ptp_draft(
    *,
    c1: str = "99214",
    c2: str = "99213",
    mod_ind: str = "0",
    quarter: str = "2027_Q1",
    category: str = "practitioner",
    author: str = "analyst_1",
    plain_text: str = "Block 99214 with 99213 in practitioner for 2027_Q1 mod 0",
) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.PTP_CUSTOM,
        payload=PTPCustomPayload(
            column_1=c1,
            column_2=c2,
            modifier_indicator=mod_ind,
            category=category,
            quarter=quarter,
            effective_date="2027-01-01",
            deletion_date=None,
            rationale="Custom payment integrity policy edit",
        ),
        author=author,
        plain_language_text=plain_text,
        change_note="Initial custom PTP draft",
    )


def _mue_draft(
    *,
    code: str = "99486",
    mue_value: int = 3,
    mai_code: int = 1,
    quarter: str = "2027_Q1",
    category: str = "practitioner",
    author: str = "analyst_2",
) -> CustomRuleDraft:
    return CustomRuleDraft(
        rule_type=CustomRuleType.MUE_CUSTOM,
        payload=MUECustomPayload(
            procedure_code=code,
            mue_value=mue_value,
            mai_code=mai_code,
            category=category,
            quarter=quarter,
            effective_date="2027-01-01",
            deletion_date="2027-03-31",
            rationale="Custom line-level utilization limit",
        ),
        author=author,
        plain_language_text="Limit 99486 to 3 units per line (MAI 1) in 2027_Q1",
        change_note="Initial custom MUE draft",
    )


def test_schema_tables_wal_and_append_only_triggers(tmp_path: Path) -> None:
    db_file = tmp_path / "rules_test.db"
    store = CustomRuleStore(db_file)
    v1 = store.create_rule(_ptp_draft(), rule_key="CR-TRIG-1", version_id="VER-TRIG-1")

    with sqlite3.connect(str(db_file)) as conn:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert {
            "custom_rules",
            "custom_rule_versions",
            "custom_rule_audit_log",
            "published_custom_snapshots",
        }.issubset(tables)

        # Foreign keys enforced
        conn.execute("PRAGMA foreign_keys = ON;")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO custom_rule_audit_log
                (event_id, rule_key, version_id, event_type, actor, timestamp_utc, details_json)
                VALUES ('AUD-BAD', 'NO_SUCH_RULE', NULL, 'TEST', 'u', '2027-01-01T00:00:00+00:00', '{}')
                """
            )

        # Append-only triggers block UPDATE and DELETE on versions & audit log
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute(
                "UPDATE custom_rule_versions SET status = 'PUBLISHED' WHERE version_id = ?",
                (v1.version_id,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute(
                "DELETE FROM custom_rule_versions WHERE version_id = ?",
                (v1.version_id,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM custom_rule_audit_log")


def test_model_validation_rejects_invalid_payloads() -> None:
    # DME PTP edits are not valid
    with pytest.raises(ValueError, match="PTP category"):
        PTPCustomPayload(
            column_1="99214", column_2="99213", modifier_indicator="0",
            category="dme", quarter="2027_Q1", effective_date="2027-01-01", rationale="x",
        )
    # Identical col1/col2 rejected
    with pytest.raises(ValueError, match="distinct"):
        PTPCustomPayload(
            column_1="99214", column_2="99214", modifier_indicator="0",
            category="practitioner", quarter="2027_Q1", effective_date="2027-01-01", rationale="x",
        )
    # Boolean MUE value rejected
    with pytest.raises(ValueError, match="mue_value"):
        MUECustomPayload(
            procedure_code="99486", mue_value=True, mai_code=1,  # type: ignore[arg-type]
            category="practitioner", quarter="2027_Q1", effective_date="2027-01-01", rationale="x",
        )
    # Mismatched draft type & payload rejected
    with pytest.raises(ValueError, match="MUECustomPayload"):
        CustomRuleDraft(
            rule_type=CustomRuleType.MUE_CUSTOM,
            payload=_ptp_draft().payload,
            author="a",
        )
    # Unexpected executable field rejected on strict deserialization
    with pytest.raises(ValueError, match="Unexpected field"):
        PTPCustomPayload.from_dict({**_ptp_draft().payload.to_dict(), "eval_code": "os.system('x')"})


def test_create_ptp_mue_versions_history_filters_and_reopen(tmp_path: Path) -> None:
    db_file = tmp_path / "rules.db"
    store = CustomRuleStore(db_file)

    p1 = store.create_rule(_ptp_draft(), rule_key="CR-PTP-1", version_id="VER-P1")
    assert p1.status is CustomRuleStatus.DRAFT
    assert p1.version_number == 1
    assert p1.parent_version_id is None
    assert p1.provenance == CUSTOM_RULE_PROVENANCE
    assert store.verify_version_integrity("CR-PTP-1", "VER-P1") is True

    m1 = store.create_rule(_mue_draft(quarter="2026_Q4", category="dme"), rule_key="CR-MUE-1", version_id="VER-M1")
    assert m1.rule_type is CustomRuleType.MUE_CUSTOM
    assert m1.quarter == "2026_Q4" and m1.category == "dme"

    # Append immutable child version pointing to parent VER-P1
    p2 = store.create_new_version(
        "CR-PTP-1",
        "VER-P1",
        _ptp_draft(mod_ind="1", plain_text="Allow modifier 1 on 99214/99213"),
        version_id="VER-P2",
        status=CustomRuleStatus.VALIDATED,
    )
    assert p2.version_number == 2
    assert p2.parent_version_id == "VER-P1"
    assert p2.payload_sha256 != p1.payload_sha256

    # Reopen DB to verify full persistence
    reopened = CustomRuleStore(db_file)
    hist = reopened.get_version_history("CR-PTP-1")
    assert [v.version_id for v in hist] == ["VER-P1", "VER-P2"]
    assert reopened.get_rule("CR-PTP-1")["current_version"].version_id == "VER-P2"

    # Filters work accurately
    assert [v.rule_key for v in reopened.list_rules(status=CustomRuleStatus.VALIDATED)] == ["CR-PTP-1"]
    assert [v.rule_key for v in reopened.list_rules(rule_type=CustomRuleType.MUE_CUSTOM)] == ["CR-MUE-1"]
    assert [v.rule_key for v in reopened.list_rules(quarter="2026_Q4", category="dme")] == ["CR-MUE-1"]
    assert reopened.list_rules(quarter="2025_Q1") == []

    # Audit log captures creation & append events
    reopened.append_audit_event("CR-PTP-1", "REVIEW_NOTE", "reviewer_1", version_id="VER-P2", details={"ok": True})
    audit = reopened.get_audit_history("CR-PTP-1")
    assert [e.event_type for e in audit] == ["RULE_CREATED", "VERSION_CREATED", "REVIEW_NOTE"]


def test_duplicate_invalid_refs_and_integrity_tamper_detection(tmp_path: Path) -> None:
    db_file = tmp_path / "rules.db"
    store = CustomRuleStore(db_file)
    store.create_rule(_ptp_draft(), rule_key="CR-1", version_id="VER-1")

    # Duplicate rule_key or version_id rejected
    with pytest.raises(DuplicateVersionError):
        store.create_rule(_ptp_draft(), rule_key="CR-1", version_id="VER-NEW")
    with pytest.raises(DuplicateVersionError):
        store.create_rule(_ptp_draft(), rule_key="CR-2", version_id="VER-1")

    # Invalid references rejected cleanly
    with pytest.raises(RuleNotFoundError):
        store.get_rule("MISSING")
    with pytest.raises(VersionNotFoundError):
        store.get_version("CR-1", "MISSING-VER")
    with pytest.raises(VersionNotFoundError):
        store.create_new_version("CR-1", "MISSING-PARENT", _ptp_draft())
    with pytest.raises(CustomRuleStoreError, match="rule_type"):
        store.create_new_version("CR-1", "VER-1", _mue_draft())

    # Simulate external tampering by dropping trigger temporarily in temp DB
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("DROP TRIGGER trg_versions_no_update")
        conn.execute(
            "UPDATE custom_rule_versions SET payload_sha256 = ? WHERE version_id = 'VER-1'",
            ("0" * 64,),
        )
    with pytest.raises(IntegrityVerificationError, match="SHA-256 mismatch"):
        store.verify_version_integrity("CR-1", "VER-1")


def test_concurrent_writes_and_transaction_rollback(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent.db"
    store = CustomRuleStore(db_file)

    def _create(i: int) -> str:
        rec = store.create_rule(_mue_draft(code=f"A{i:04d}"), rule_key=f"CR-C-{i}", version_id=f"VER-C-{i}")
        return rec.rule_key

    with ThreadPoolExecutor(max_workers=8) as pool:
        keys = list(pool.map(_create, range(24)))
    assert len(set(keys)) == 24
    assert len(store.list_rules()) == 24

    # Failed write with duplicate version_id must not leave an orphan rule row
    with pytest.raises(DuplicateVersionError):
        store.create_rule(_ptp_draft(), rule_key="CR-ORPHAN", version_id="VER-C-0")
    with pytest.raises(RuleNotFoundError):
        store.get_rule("CR-ORPHAN")
