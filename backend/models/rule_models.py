"""Strongly typed rule models and immutable version snapshot for PS3.

NOTE: Defines ONLY the domain data models for CMS NCCI PTP and MUE rules and
their versioned repository snapshots. Does NOT implement PTP/MUE claim
evaluation, modifier bypass adjudication, hot reload, or explanation services.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

RuleQuarter = Literal["2026_Q4", "2027_Q1"]
PTPSetting = Literal["practitioner", "hospital"]
MUESetting = Literal["practitioner", "hospital", "dme"]
ModifierIndicator = Literal["0", "1", "9"]
CompletenessStatus = Literal["complete", "partial", "blocked"]

VALID_PTP_SETTINGS: frozenset[str] = frozenset({"practitioner", "hospital"})
VALID_MUE_SETTINGS: frozenset[str] = frozenset({"practitioner", "hospital", "dme"})
VALID_MODIFIER_INDICATORS: frozenset[str] = frozenset({"0", "1", "9"})
VALID_MAI_CODES: frozenset[int] = frozenset({1, 2, 3})


def _validate_iso_date(value: str | None, field_name: str) -> None:
    if value is None:
        return
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD)") from exc


@dataclass(frozen=True, slots=True)
class PTPRule:
    """Single CMS NCCI Procedure-to-Procedure (PTP) edit record (including historical spans)."""

    column_1: str
    column_2: str
    modifier_indicator: ModifierIndicator
    effective_date: str | None
    deletion_date: str | None
    in_existence_prior_1996: bool
    ptp_edit_rationale: str
    category: PTPSetting
    quarter: str
    version: str
    quarter_start_inclusive: str
    quarter_end_exclusive: str
    source_filename: str
    source_zip: str
    source_sha256: str
    completeness_status: CompletenessStatus = "complete"
    rule_provenance: str = "cms_official_ama_licensed"

    def __post_init__(self) -> None:
        if not self.column_1 or not self.column_2:
            raise ValueError("PTPRule column_1 and column_2 must be non-empty strings")
        if self.modifier_indicator not in VALID_MODIFIER_INDICATORS:
            raise ValueError(f"Invalid PTP modifier_indicator: {self.modifier_indicator!r}")
        if self.category not in VALID_PTP_SETTINGS:
            raise ValueError(f"Invalid PTP category: {self.category!r}")
        _validate_iso_date(self.effective_date, "effective_date")
        _validate_iso_date(self.deletion_date, "deletion_date")
        _validate_iso_date(self.quarter_start_inclusive, "quarter_start_inclusive")
        _validate_iso_date(self.quarter_end_exclusive, "quarter_end_exclusive")

    @property
    def is_deleted(self) -> bool:
        """True if CMS assigned an explicit deletion date to this edit span."""
        return self.deletion_date is not None

    @property
    def is_currently_active_in_release(self) -> bool:
        """True if this span has no deletion date in its CMS quarterly release."""
        return self.deletion_date is None

    def is_effective_on(self, service_date: str, *, exclude_not_applicable: bool = False) -> bool:
        """Check whether this rule span covers service_date (YYYY-MM-DD).

        CMS PTP semantics:
        - effective_date is INCLUSIVE (effective_date <= service_date).
        - deletion_date is INCLUSIVE when populated (service_date <= deletion_date),
          matching verified transitions such as ('33274', '33227'):
          2019-01-01..2026-12-31 (mod=0) followed by 2027-01-01..None (mod=1).
        - modifier_indicator == '9' denotes "not applicable"; excluded only when
          exclude_not_applicable=True.
        """
        _validate_iso_date(service_date, "service_date")
        if exclude_not_applicable and self.modifier_indicator == "9":
            return False
        if self.effective_date is not None and service_date < self.effective_date:
            return False
        if self.deletion_date is not None and service_date > self.deletion_date:
            return False
        return True


@dataclass(frozen=True, slots=True)
class MUERule:
    """Single CMS NCCI Medically Unlikely Edit (MUE) record."""

    procedure_code: str
    mue_value: int
    mai_code: int
    mai_label: str
    rationale: str
    category: MUESetting
    quarter: str
    effective_date: str
    quarter_end_exclusive: str | None
    source_filename: str
    source_sha256: str
    completeness_status: CompletenessStatus = "complete"
    rule_provenance: str = "cms_official_public"

    def __post_init__(self) -> None:
        if not self.procedure_code:
            raise ValueError("MUERule procedure_code must be non-empty")
        if isinstance(self.mue_value, bool) or self.mue_value < 0:
            raise ValueError(f"Invalid mue_value: {self.mue_value!r}")
        if self.mai_code not in VALID_MAI_CODES:
            raise ValueError(f"Invalid mai_code: {self.mai_code!r} (expected 1, 2, or 3)")
        if self.category not in VALID_MUE_SETTINGS:
            raise ValueError(f"Invalid MUE category: {self.category!r}")
        _validate_iso_date(self.effective_date, "effective_date")
        _validate_iso_date(self.quarter_end_exclusive, "quarter_end_exclusive")

    def is_effective_in_quarter(self, service_date: str) -> bool:
        """Check whether service_date falls inside [effective_date, quarter_end_exclusive)."""
        _validate_iso_date(service_date, "service_date")
        if service_date < self.effective_date:
            return False
        if self.quarter_end_exclusive is not None and service_date >= self.quarter_end_exclusive:
            return False
        return True


@dataclass(frozen=True)
class TableMetadata:
    """Provenance and audit counts for a single loaded PTP or MUE table."""

    rule_type: Literal["ptp", "mue"]
    quarter: str
    category: str
    version: str | None
    row_count: int
    active_row_count: int
    deleted_row_count: int
    duplicate_exact_row_count: int
    parquet_path: str
    parquet_sha256: str
    completeness_status: CompletenessStatus


@dataclass(frozen=True)
class RuleVersionSnapshot:
    """Immutable metadata snapshot describing a loaded quarterly version set.

    Stores version windows, table metadata, and provenance summaries without
    duplicating raw rule rows or mixing quarterly releases.
    """

    snapshot_id: str
    loaded_at_utc: str
    quarter_windows: dict[str, tuple[str, str]]
    ptp_metadata: dict[tuple[str, str], TableMetadata] = field(default_factory=dict)
    mue_metadata: dict[tuple[str, str], TableMetadata] = field(default_factory=dict)
    unavailable_historical_eras: tuple[str, ...] = ()

    @property
    def loaded_quarters(self) -> tuple[str, ...]:
        return tuple(sorted(self.quarter_windows.keys()))

    @property
    def total_ptp_rows(self) -> int:
        return sum(m.row_count for m in self.ptp_metadata.values())

    @property
    def total_mue_rows(self) -> int:
        return sum(m.row_count for m in self.mue_metadata.values())
