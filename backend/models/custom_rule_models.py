"""Typed immutable domain models for Smart Rule Editor custom rules (Stage 10B).

Official CMS PTP and MUE datasets remain authoritative and read-only. User-authored
custom rules carry explicit provenance (`custom_user_authored`), strict typed payloads
(no arbitrary Python, SQL, or callbacks), UTC-aware timestamps, and deterministic
SHA-256 payload digests for full auditability.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Any, Literal

from backend.models.rule_models import (
    VALID_MAI_CODES,
    VALID_MODIFIER_INDICATORS,
    VALID_MUE_SETTINGS,
    VALID_PTP_SETTINGS,
)

CUSTOM_RULE_PROVENANCE = "custom_user_authored"

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_QUARTER_RE = re.compile(r"^\d{4}_Q[1-4]$")
_PROC_CODE_RE = re.compile(r"^[A-Z0-9]{4,7}$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


class CustomRuleType(str, Enum):
    """Supported custom-rule domains."""

    PTP_CUSTOM = "PTP_CUSTOM"
    MUE_CUSTOM = "MUE_CUSTOM"


class CustomRuleStatus(str, Enum):
    """Immutable version lifecycle statuses."""

    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    SIMULATED = "SIMULATED"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    ROLLED_BACK = "ROLLED_BACK"
    REJECTED = "REJECTED"


ConflictSeverity = Literal["BLOCKER", "WARNING", "INFO"]


def utc_now_iso() -> str:
    """Return current UTC timestamp in strict ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def validate_utc_iso_timestamp(value: str, field_name: str = "timestamp_utc") -> str:
    """Verify timestamp is a strict timezone-aware UTC ISO-8601 string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty ISO-8601 UTC timestamp string.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 timestamp for {field_name}: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be UTC-aware (offset +00:00), got {value!r}")
    return value


def _validate_iso_date(value: str | None, field_name: str, *, allow_none: bool) -> None:
    if value is None:
        if allow_none:
            return
        raise ValueError(f"{field_name} is required (expected YYYY-MM-DD).")
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise ValueError(f"Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD).")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date for {field_name}: {value!r}") from exc


def _validate_quarter(quarter: str) -> None:
    if not isinstance(quarter, str) or not _QUARTER_RE.match(quarter):
        raise ValueError(f"quarter must match YYYY_QN format (e.g. '2027_Q1'), got {quarter!r}.")


def _validate_code(code: str, field_name: str) -> None:
    if not isinstance(code, str) or not _PROC_CODE_RE.match(code):
        raise ValueError(
            f"Invalid HCPCS/CPT code for {field_name}: {code!r} "
            "(expected 4-7 uppercase alphanumeric characters)."
        )


def _validate_identifier(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not _IDENTIFIER_RE.match(value):
        raise ValueError(f"Invalid identifier for {field_name}: {value!r}.")


def _validate_non_empty_text(value: str, field_name: str, *, max_len: int = 2000) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    if len(value) > max_len:
        raise ValueError(f"{field_name} exceeds maximum length of {max_len} characters.")


def canonical_json_dumps(data: dict[str, Any]) -> str:
    """Serialize a dictionary deterministically for hashing and immutable storage."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_payload_sha256(payload_json: str) -> str:
    """Compute SHA-256 hex digest over canonical JSON payload text."""
    return hashlib.sha256(payload_json.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PTPCustomPayload:
    """Strongly validated structured payload for a custom PTP edit rule."""

    column_1: str
    column_2: str
    modifier_indicator: str
    category: str
    quarter: str
    effective_date: str
    rationale: str
    deletion_date: str | None = None

    def __post_init__(self) -> None:
        c1 = self.column_1.strip().upper() if isinstance(self.column_1, str) else ""
        c2 = self.column_2.strip().upper() if isinstance(self.column_2, str) else ""
        object.__setattr__(self, "column_1", c1)
        object.__setattr__(self, "column_2", c2)
        _validate_code(c1, "column_1")
        _validate_code(c2, "column_2")
        if c1 == c2:
            raise ValueError("Custom PTP column_1 and column_2 must be distinct procedure codes.")
        if self.modifier_indicator not in VALID_MODIFIER_INDICATORS:
            raise ValueError(
                f"Invalid modifier_indicator: {self.modifier_indicator!r} (expected '0', '1', or '9')."
            )
        if self.category not in VALID_PTP_SETTINGS:
            raise ValueError(
                f"Invalid PTP category: {self.category!r} "
                f"(expected one of {sorted(VALID_PTP_SETTINGS)}; DME does not publish PTP edits)."
            )
        _validate_quarter(self.quarter)
        _validate_iso_date(self.effective_date, "effective_date", allow_none=False)
        _validate_iso_date(self.deletion_date, "deletion_date", allow_none=True)
        if self.deletion_date is not None and self.deletion_date < self.effective_date:
            raise ValueError("deletion_date cannot be earlier than effective_date.")
        _validate_non_empty_text(self.rationale, "rationale", max_len=1000)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PTPCustomPayload":
        allowed = {
            "column_1",
            "column_2",
            "modifier_indicator",
            "category",
            "quarter",
            "effective_date",
            "deletion_date",
            "rationale",
        }
        extra = set(data.keys()) - allowed
        if extra:
            raise ValueError(f"Unexpected field(s) in PTP custom payload: {sorted(extra)}")
        return cls(**data)


@dataclass(frozen=True, slots=True)
class MUECustomPayload:
    """Strongly validated structured payload for a custom MUE edit rule."""

    procedure_code: str
    mue_value: int
    mai_code: int
    category: str
    quarter: str
    effective_date: str
    rationale: str
    deletion_date: str | None = None

    def __post_init__(self) -> None:
        code = self.procedure_code.strip().upper() if isinstance(self.procedure_code, str) else ""
        object.__setattr__(self, "procedure_code", code)
        _validate_code(code, "procedure_code")
        if isinstance(self.mue_value, bool) or not isinstance(self.mue_value, int) or self.mue_value < 0:
            raise ValueError(f"mue_value must be a non-negative int, got {self.mue_value!r}.")
        if isinstance(self.mai_code, bool) or self.mai_code not in VALID_MAI_CODES:
            raise ValueError(f"mai_code must be 1, 2, or 3, got {self.mai_code!r}.")
        if self.category not in VALID_MUE_SETTINGS:
            raise ValueError(
                f"Invalid MUE category: {self.category!r} (expected one of {sorted(VALID_MUE_SETTINGS)})."
            )
        _validate_quarter(self.quarter)
        _validate_iso_date(self.effective_date, "effective_date", allow_none=False)
        _validate_iso_date(self.deletion_date, "deletion_date", allow_none=True)
        if self.deletion_date is not None and self.deletion_date < self.effective_date:
            raise ValueError("deletion_date cannot be earlier than effective_date.")
        _validate_non_empty_text(self.rationale, "rationale", max_len=1000)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MUECustomPayload":
        allowed = {
            "procedure_code",
            "mue_value",
            "mai_code",
            "category",
            "quarter",
            "effective_date",
            "deletion_date",
            "rationale",
        }
        extra = set(data.keys()) - allowed
        if extra:
            raise ValueError(f"Unexpected field(s) in MUE custom payload: {sorted(extra)}")
        return cls(**data)


CustomRulePayload = PTPCustomPayload | MUECustomPayload


def deserialize_payload(rule_type: CustomRuleType, payload_json: str) -> CustomRulePayload:
    """Strictly parse canonical JSON into a typed PTP or MUE custom payload."""
    raw = json.loads(payload_json)
    if not isinstance(raw, dict):
        raise ValueError("Custom rule payload JSON must decode to an object.")
    if rule_type is CustomRuleType.PTP_CUSTOM:
        return PTPCustomPayload.from_dict(raw)
    if rule_type is CustomRuleType.MUE_CUSTOM:
        return MUECustomPayload.from_dict(raw)
    raise ValueError(f"Unsupported CustomRuleType: {rule_type!r}")


@dataclass(frozen=True, slots=True)
class CustomRuleDraft:
    """User-authored draft input ready to be persisted as an immutable rule version."""

    rule_type: CustomRuleType
    payload: CustomRulePayload
    author: str
    plain_language_text: str | None = None
    change_note: str | None = None
    provenance: str = CUSTOM_RULE_PROVENANCE

    def __post_init__(self) -> None:
        if not isinstance(self.rule_type, CustomRuleType):
            raise ValueError(f"rule_type must be a CustomRuleType enum, got {self.rule_type!r}.")
        if self.rule_type is CustomRuleType.PTP_CUSTOM and not isinstance(self.payload, PTPCustomPayload):
            raise ValueError("PTP_CUSTOM draft requires a PTPCustomPayload instance.")
        if self.rule_type is CustomRuleType.MUE_CUSTOM and not isinstance(self.payload, MUECustomPayload):
            raise ValueError("MUE_CUSTOM draft requires an MUECustomPayload instance.")
        _validate_non_empty_text(self.author, "author", max_len=128)
        if self.plain_language_text is not None and len(self.plain_language_text) > 4000:
            raise ValueError("plain_language_text exceeds 4000 characters.")
        if self.change_note is not None and len(self.change_note) > 1000:
            raise ValueError("change_note exceeds 1000 characters.")
        if self.provenance != CUSTOM_RULE_PROVENANCE:
            raise ValueError(
                f"Custom rule provenance must be {CUSTOM_RULE_PROVENANCE!r}, got {self.provenance!r}."
            )

    def to_canonical_json(self) -> str:
        return canonical_json_dumps(self.payload.to_dict())

    def compute_sha256(self) -> str:
        return compute_payload_sha256(self.to_canonical_json())


@dataclass(frozen=True, slots=True)
class CustomRuleVersionRecord:
    """Immutable persisted version record for a logical custom rule."""

    version_id: str
    rule_key: str
    parent_version_id: str | None
    version_number: int
    rule_type: CustomRuleType
    status: CustomRuleStatus
    author: str
    created_at_utc: str
    quarter: str
    category: str
    payload: CustomRulePayload
    payload_json: str
    plain_language_text: str | None
    change_note: str | None
    payload_sha256: str
    provenance: str = CUSTOM_RULE_PROVENANCE

    def __post_init__(self) -> None:
        _validate_identifier(self.version_id, "version_id")
        _validate_identifier(self.rule_key, "rule_key")
        if self.parent_version_id is not None:
            _validate_identifier(self.parent_version_id, "parent_version_id")
        if self.version_number < 1:
            raise ValueError("version_number must be >= 1.")
        validate_utc_iso_timestamp(self.created_at_utc, "created_at_utc")
        if not isinstance(self.rule_type, CustomRuleType):
            raise ValueError("rule_type must be CustomRuleType.")
        if not isinstance(self.status, CustomRuleStatus):
            raise ValueError("status must be CustomRuleStatus.")

    def verify_sha256(self) -> bool:
        """Return True iff stored payload_sha256 matches canonical payload_json."""
        return compute_payload_sha256(self.payload_json) == self.payload_sha256

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "rule_key": self.rule_key,
            "parent_version_id": self.parent_version_id,
            "version_number": self.version_number,
            "rule_type": self.rule_type.value,
            "status": self.status.value,
            "author": self.author,
            "created_at_utc": self.created_at_utc,
            "quarter": self.quarter,
            "category": self.category,
            "payload": self.payload.to_dict(),
            "plain_language_text": self.plain_language_text,
            "change_note": self.change_note,
            "payload_sha256": self.payload_sha256,
            "provenance": self.provenance,
        }


@dataclass(frozen=True, slots=True)
class RuleConflictFinding:
    """Immutable duplicate/conflict finding emitted during Stage 10C validation."""

    conflict_type: str
    severity: ConflictSeverity
    message: str
    existing_rule_source: str
    existing_rule_ref: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ImpactSimulationReport:
    """Immutable read-only impact simulation output model for Stage 10D."""

    rule_key: str
    version_id: str
    cms_snapshot_id: str
    quarter: str
    category: str
    claims_evaluated: int
    lines_evaluated: int
    affected_claims: int
    affected_lines: int
    new_conflicts: int
    resolved_conflicts: int
    is_simulated: bool
    simulated_at_utc: str
    outcome_transitions: dict[str, int] = field(default_factory=dict)
    sample_diffs: tuple[dict[str, Any], ...] = ()
    limitation_note: str | None = None

    def __post_init__(self) -> None:
        validate_utc_iso_timestamp(self.simulated_at_utc, "simulated_at_utc")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["sample_diffs"] = list(self.sample_diffs)
        return d


@dataclass(frozen=True, slots=True)
class CustomRuleAuditEvent:
    """Immutable append-only audit record describing a custom-rule event."""

    event_id: str
    rule_key: str
    version_id: str | None
    event_type: str
    actor: str
    timestamp_utc: str
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _validate_identifier(self.event_id, "event_id")
        _validate_identifier(self.rule_key, "rule_key")
        if self.version_id is not None:
            _validate_identifier(self.version_id, "version_id")
        _validate_non_empty_text(self.event_type, "event_type", max_len=64)
        _validate_non_empty_text(self.actor, "actor", max_len=128)
        validate_utc_iso_timestamp(self.timestamp_utc, "timestamp_utc")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CustomRuleSnapshotMetadata:
    """Planned metadata model for published_custom_snapshots (activated in Stage 10D)."""

    snapshot_id: str
    quarter: str
    version_ids: tuple[str, ...]
    created_at_utc: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _validate_identifier(self.snapshot_id, "snapshot_id")
        _validate_quarter(self.quarter)
        validate_utc_iso_timestamp(self.created_at_utc, "created_at_utc")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["version_ids"] = list(self.version_ids)
        return d
