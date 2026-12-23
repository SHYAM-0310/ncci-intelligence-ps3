"""Pydantic v2 request and response schemas for the PS3 High-Throughput Rules Engine API.

All response schemas are safe for external clients: local filesystem paths are
stripped to basenames and raw tracebacks are never serialized.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUESetting, RuleVersionSnapshot, TableMetadata
from backend.services.claim_pipeline import BatchProcessingResult, ClaimProcessingResult
from backend.services.rule_hot_reload import EngineRuntimeBundle, ReloadEvent

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_QUARTER_RE = re.compile(r"^\d{4}_Q[1-4]$")
_PATH_REDACT_RE = re.compile(
    r"(?:[A-Za-z]:\\(?:[^\\/:*?\"<>|\r\n\s]+\\)*[^\\/:*?\"<>|\r\n\s]+)"
    r"|(?:/(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_.\-]+)"
)

ClaimTypeLiteral = Literal["carrier", "outpatient", "inpatient", "dme"]
CategoryLiteral = Literal["practitioner", "hospital", "dme"]

_DEFAULT_CLAIM_TYPE_BY_CATEGORY: dict[str, ClaimTypeLiteral] = {
    "practitioner": "carrier",
    "hospital": "outpatient",
    "dme": "dme",
}


def sanitize_error_detail(detail: str | None) -> str | None:
    """Strip host filesystem paths and multi-line tracebacks from error details."""
    if detail is None:
        return None
    first_line = detail.strip().splitlines()[0] if detail.strip() else ""
    redacted = _PATH_REDACT_RE.sub("<path>", first_line)
    if len(redacted) > 300:
        return redacted[:297] + "..."
    return redacted or None


def _validate_strict_iso_date(value: str, field_name: str) -> str:
    if not _ISO_DATE_RE.match(value):
        raise ValueError(f"{field_name} must use strict YYYY-MM-DD format (got {value!r}).")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} is not a valid calendar date: {value!r}.") from exc
    return value


class ClaimLineRequest(BaseModel):
    """Single claim line submitted via HTTP API."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    claim_line_id: str = Field(..., min_length=1, max_length=128)
    claim_id: str | None = Field(default=None, min_length=1, max_length=128)
    beneficiary_id: str | None = Field(default=None, min_length=1, max_length=128)
    provider_id: str | None = Field(default=None, min_length=1, max_length=128)
    date_of_service: str | None = None
    procedure_code: str | None = Field(default=None, max_length=16)
    modifier_1: str | None = None
    modifier_2: str | None = None
    modifier_3: str | None = None
    modifier_4: str | None = None
    units: int | None = Field(default=None, ge=0)
    diagnosis_codes: list[str] = Field(default_factory=list)
    icd9_procedure_codes: list[str] = Field(default_factory=list)
    place_of_service: str | None = Field(default=None, max_length=16)
    claim_type: ClaimTypeLiteral | None = None
    source_dataset: str = Field(default="api_request", min_length=1, max_length=128)
    segment_number: int | None = Field(default=None, ge=1)
    is_synthetic_field: bool = False
    synthetic_fields: list[str] = Field(default_factory=list)
    synthetic_generation_method: str | None = None

    @field_validator("date_of_service")
    @classmethod
    def _check_line_dos(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_strict_iso_date(v, "date_of_service")

    @field_validator("procedure_code")
    @classmethod
    def _normalize_proc_code(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        return v.upper()

    @field_validator("modifier_1", "modifier_2", "modifier_3", "modifier_4")
    @classmethod
    def _check_modifier(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        mod = v.upper()
        if len(mod) != 2 or not mod.isalnum():
            raise ValueError(f"Modifier must be exactly 2 alphanumeric characters (got {v!r}).")
        return mod

    @field_validator("units", mode="before")
    @classmethod
    def _reject_bool_units(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError("units must be a non-negative integer, not boolean.")
        return v

    @model_validator(mode="after")
    def _check_synthetic_metadata(self) -> "ClaimLineRequest":
        if not self.is_synthetic_field:
            if self.synthetic_fields:
                raise ValueError("synthetic_fields must be empty when is_synthetic_field is False.")
            if self.synthetic_generation_method is not None:
                raise ValueError(
                    "synthetic_generation_method must be None when is_synthetic_field is False."
                )
        else:
            if not self.synthetic_fields or not self.synthetic_generation_method:
                raise ValueError(
                    "synthetic_fields and synthetic_generation_method are required when "
                    "is_synthetic_field is True."
                )
        return self

    def to_canonical(
        self,
        *,
        default_claim_id: str,
        default_dos: str,
        default_claim_type: ClaimTypeLiteral,
        default_beneficiary_id: str | None,
        default_provider_id: str | None,
    ) -> CanonicalClaimLine:
        """Convert request line into Stage 2 CanonicalClaimLine without inventing missing data."""
        return CanonicalClaimLine(
            claim_id=self.claim_id if self.claim_id is not None else default_claim_id,
            claim_line_id=self.claim_line_id,
            beneficiary_id=self.beneficiary_id if self.beneficiary_id is not None else (default_beneficiary_id or ""),
            provider_id=self.provider_id if self.provider_id is not None else default_provider_id,
            date_of_service=self.date_of_service if self.date_of_service is not None else default_dos,
            procedure_code=self.procedure_code,
            claim_type=self.claim_type if self.claim_type is not None else default_claim_type,
            source_dataset=self.source_dataset,
            segment_number=self.segment_number,
            modifier_1=self.modifier_1,
            modifier_2=self.modifier_2,
            modifier_3=self.modifier_3,
            modifier_4=self.modifier_4,
            units=self.units,
            diagnosis_codes=list(self.diagnosis_codes),
            icd9_procedure_codes=list(self.icd9_procedure_codes),
            place_of_service=self.place_of_service,
            is_synthetic_field=self.is_synthetic_field,
            synthetic_fields=list(self.synthetic_fields),
            synthetic_generation_method=self.synthetic_generation_method,
        )


class ClaimProcessRequest(BaseModel):
    """Request payload for POST /api/v1/claims/process."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    claim_id: str = Field(..., min_length=1, max_length=128)
    date_of_service: str
    category: CategoryLiteral
    lines: list[ClaimLineRequest] = Field(..., min_length=1, max_length=500)
    beneficiary_id: str | None = Field(default=None, min_length=1, max_length=128)
    provider_id: str | None = Field(default=None, min_length=1, max_length=128)
    claim_type: ClaimTypeLiteral | None = None
    simulation_quarter: str | None = None
    include_not_applicable: bool = False
    include_non_violating: bool = True
    apply_custom_overlay: bool = False

    @field_validator("date_of_service")
    @classmethod
    def _check_dos(cls, v: str) -> str:
        return _validate_strict_iso_date(v, "date_of_service")

    @field_validator("simulation_quarter")
    @classmethod
    def _check_sim_quarter(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not _QUARTER_RE.match(v):
            raise ValueError(
                f"simulation_quarter must match YYYY_QN format (e.g. '2027_Q1'), got {v!r}."
            )
        return v

    def to_canonical_lines(self) -> list[CanonicalClaimLine]:
        default_type = self.claim_type or _DEFAULT_CLAIM_TYPE_BY_CATEGORY[self.category]
        return [
            ln.to_canonical(
                default_claim_id=self.claim_id,
                default_dos=self.date_of_service,
                default_claim_type=default_type,
                default_beneficiary_id=self.beneficiary_id,
                default_provider_id=self.provider_id,
            )
            for ln in self.lines
        ]


class ClaimBatchRequest(BaseModel):
    """Request payload for POST /api/v1/claims/batch."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: CategoryLiteral
    claims: list[ClaimProcessRequest] = Field(..., min_length=1, max_length=5000)
    simulation_quarter: str | None = None
    include_not_applicable: bool = False
    include_non_violating: bool = True
    apply_custom_overlay: bool = False

    @field_validator("simulation_quarter")
    @classmethod
    def _check_sim_quarter(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not _QUARTER_RE.match(v):
            raise ValueError(
                f"simulation_quarter must match YYYY_QN format (e.g. '2027_Q1'), got {v!r}."
            )
        return v

    @model_validator(mode="after")
    def _check_consistent_category_and_sim(self) -> "ClaimBatchRequest":
        for idx, clm in enumerate(self.claims):
            if clm.category != self.category:
                raise ValueError(
                    f"claims[{idx}].category ({clm.category!r}) must match batch category "
                    f"({self.category!r})."
                )
            if clm.simulation_quarter is not None and clm.simulation_quarter != self.simulation_quarter:
                raise ValueError(
                    f"claims[{idx}].simulation_quarter ({clm.simulation_quarter!r}) conflicts "
                    f"with batch simulation_quarter ({self.simulation_quarter!r})."
                )
        return self


class HealthResponse(BaseModel):
    """Response for GET /health."""

    status: Literal["ok", "unavailable"]
    service: str = "ps3-rules-engine-api"
    active_bundle_available: bool
    active_snapshot_id: str | None = None
    loaded_quarters: list[str] = Field(default_factory=list)


class TableMetadataResponse(BaseModel):
    """Sanitized rule table metadata (no absolute host filesystem paths)."""

    rule_type: Literal["ptp", "mue"]
    quarter: str
    category: str
    version: str | None
    row_count: int
    active_row_count: int
    deleted_row_count: int
    duplicate_exact_row_count: int
    table_file: str
    parquet_sha256: str
    completeness_status: str

    @classmethod
    def from_domain(cls, meta: TableMetadata) -> "TableMetadataResponse":
        return cls(
            rule_type=meta.rule_type,
            quarter=meta.quarter,
            category=meta.category,
            version=meta.version,
            row_count=meta.row_count,
            active_row_count=meta.active_row_count,
            deleted_row_count=meta.deleted_row_count,
            duplicate_exact_row_count=meta.duplicate_exact_row_count,
            table_file=Path(meta.parquet_path).name,
            parquet_sha256=meta.parquet_sha256,
            completeness_status=meta.completeness_status,
        )


class RuleVersionsResponse(BaseModel):
    """Response for GET /api/v1/rules/versions."""

    active_snapshot_id: str
    loaded_at_utc: str
    loaded_quarters: list[str]
    quarter_windows: dict[str, tuple[str, str]]
    total_ptp_rows: int
    total_mue_rows: int
    ptp_tables: list[TableMetadataResponse]
    mue_tables: list[TableMetadataResponse]
    unavailable_historical_eras: list[str]

    @classmethod
    def from_snapshot(cls, snap: RuleVersionSnapshot) -> "RuleVersionsResponse":
        return cls(
            active_snapshot_id=snap.snapshot_id,
            loaded_at_utc=snap.loaded_at_utc,
            loaded_quarters=list(snap.loaded_quarters),
            quarter_windows=dict(snap.quarter_windows),
            total_ptp_rows=snap.total_ptp_rows,
            total_mue_rows=snap.total_mue_rows,
            ptp_tables=[TableMetadataResponse.from_domain(m) for _k, m in sorted(snap.ptp_metadata.items())],
            mue_tables=[TableMetadataResponse.from_domain(m) for _k, m in sorted(snap.mue_metadata.items())],
            unavailable_historical_eras=list(snap.unavailable_historical_eras),
        )


class ActiveRuleBundleResponse(BaseModel):
    """Response for GET /api/v1/rules/active."""

    snapshot_id: str
    activated_at_utc: str
    loaded_at_utc: str
    loaded_quarters: list[str]
    quarter_windows: dict[str, tuple[str, str]]
    total_ptp_rows: int
    total_mue_rows: int
    ptp_versions: dict[str, str | None]
    mue_versions: dict[str, str | None]
    unavailable_historical_eras: list[str]

    @classmethod
    def from_bundle(cls, bundle: EngineRuntimeBundle) -> "ActiveRuleBundleResponse":
        snap = bundle.snapshot
        return cls(
            snapshot_id=bundle.snapshot_id,
            activated_at_utc=bundle.activated_at_utc,
            loaded_at_utc=snap.loaded_at_utc,
            loaded_quarters=list(snap.loaded_quarters),
            quarter_windows=dict(snap.quarter_windows),
            total_ptp_rows=snap.total_ptp_rows,
            total_mue_rows=snap.total_mue_rows,
            ptp_versions={f"{q}:{cat}": m.version for (q, cat), m in sorted(snap.ptp_metadata.items())},
            mue_versions={f"{q}:{cat}": m.version for (q, cat), m in sorted(snap.mue_metadata.items())},
            unavailable_historical_eras=list(snap.unavailable_historical_eras),
        )


class ReloadRequest(BaseModel):
    """Optional request payload for POST /api/v1/rules/reload."""

    model_config = ConfigDict(extra="forbid")

    blocking: bool = False


class ReloadEventResponse(BaseModel):
    """Sanitized response representing one RuleHotReloadManager reload attempt."""

    attempt_id: str
    timestamp_utc: str
    status: Literal["SUCCEEDED", "FAILED", "REJECTED_CONCURRENT"]
    previous_snapshot_id: str | None
    new_snapshot_id: str | None
    quarters: list[str]
    versions: dict[str, str | None]
    duration_ms: float
    error_detail: str | None = None

    @classmethod
    def from_domain(cls, event: ReloadEvent) -> "ReloadEventResponse":
        return cls(
            attempt_id=event.attempt_id,
            timestamp_utc=event.timestamp_utc,
            status=event.status,
            previous_snapshot_id=event.previous_snapshot_id,
            new_snapshot_id=event.new_snapshot_id,
            quarters=list(event.quarters),
            versions=dict(event.versions),
            duration_ms=event.duration_ms,
            error_detail=sanitize_error_detail(event.error_detail),
        )


class ReloadHistoryResponse(BaseModel):
    """Response for GET /api/v1/rules/reload-history."""

    total_events: int
    events: list[ReloadEventResponse]


class ClaimProcessResponse(BaseModel):
    """Structured API response mirroring Stage 6 ClaimProcessingResult."""

    snapshot_id: str
    claim_id: str | None
    date_of_service: str | None
    selected_quarter: str | None
    resolution_mode: str | None
    category: MUESetting
    input_line_count: int
    processing_status: str
    validation_issues: list[str]
    ptp_report: dict[str, Any] | None
    mue_report: dict[str, Any] | None
    explanation_report: dict[str, Any] | None
    summary_counts: dict[str, int]
    is_simulated: bool
    limitation_note: str | None = None
    elapsed_ms: float
    custom_overlay_applied: bool = False
    custom_overlay_snapshot_id: str | None = None
    custom_overlay_version: int | None = None
    custom_findings: list[dict[str, Any]] = Field(default_factory=list)
    custom_finding_counts: dict[str, int] = Field(default_factory=dict)

    @classmethod
    def from_result(
        cls,
        result: ClaimProcessingResult,
        snapshot_id: str,
        *,
        custom_overlay_applied: bool = False,
        custom_overlay_snapshot_id: str | None = None,
        custom_overlay_version: int | None = None,
        custom_findings: list[dict[str, Any]] | None = None,
        custom_finding_counts: dict[str, int] | None = None,
    ) -> "ClaimProcessResponse":
        d = result.to_dict()
        return cls(
            snapshot_id=snapshot_id,
            claim_id=d["claim_id"],
            date_of_service=d["date_of_service"],
            selected_quarter=d["selected_quarter"],
            resolution_mode=d["resolution_mode"],
            category=d["category"],
            input_line_count=d["input_line_count"],
            processing_status=d["processing_status"],
            validation_issues=list(d["validation_issues"]),
            ptp_report=d["ptp_report"],
            mue_report=d["mue_report"],
            explanation_report=d["explanation_report"],
            summary_counts=dict(d["summary_counts"]),
            is_simulated=d["is_simulated"],
            limitation_note=d["limitation_note"],
            elapsed_ms=d["elapsed_ms"],
            custom_overlay_applied=custom_overlay_applied,
            custom_overlay_snapshot_id=custom_overlay_snapshot_id,
            custom_overlay_version=custom_overlay_version,
            custom_findings=list(custom_findings) if custom_findings else [],
            custom_finding_counts=dict(custom_finding_counts) if custom_finding_counts else {},
        )


class ClaimBatchResponse(BaseModel):
    """Structured API response mirroring Stage 6 BatchProcessingResult."""

    snapshot_id: str
    category: MUESetting
    total_claims: int
    total_input_lines: int
    evaluated_count: int
    invalid_or_failed_count: int
    selected_quarters: list[str]
    is_simulated: bool
    elapsed_ms: float
    custom_overlay_applied: bool = False
    custom_overlay_snapshot_id: str | None = None
    custom_overlay_version: int | None = None
    results: list[ClaimProcessResponse]

    @classmethod
    def from_batch_result(
        cls,
        batch: BatchProcessingResult,
        snapshot_id: str,
        *,
        custom_overlay_applied: bool = False,
        custom_overlay_snapshot_id: str | None = None,
        custom_overlay_version: int | None = None,
        per_claim_custom_findings: list[list[dict[str, Any]]] | None = None,
        per_claim_custom_counts: list[dict[str, int]] | None = None,
    ) -> "ClaimBatchResponse":
        claim_responses: list[ClaimProcessResponse] = []
        for idx, r in enumerate(batch.results):
            c_findings = (
                per_claim_custom_findings[idx]
                if per_claim_custom_findings is not None
                else None
            )
            c_counts = (
                per_claim_custom_counts[idx]
                if per_claim_custom_counts is not None
                else None
            )
            claim_responses.append(
                ClaimProcessResponse.from_result(
                    r,
                    snapshot_id,
                    custom_overlay_applied=custom_overlay_applied,
                    custom_overlay_snapshot_id=custom_overlay_snapshot_id,
                    custom_overlay_version=custom_overlay_version,
                    custom_findings=c_findings,
                    custom_finding_counts=c_counts,
                )
            )
        return cls(
            snapshot_id=snapshot_id,
            category=batch.category,
            total_claims=batch.total_claims,
            total_input_lines=batch.total_input_lines,
            evaluated_count=batch.evaluated_count,
            invalid_or_failed_count=batch.invalid_or_failed_count,
            selected_quarters=list(batch.selected_quarters),
            is_simulated=batch.is_simulated,
            elapsed_ms=batch.elapsed_ms,
            custom_overlay_applied=custom_overlay_applied,
            custom_overlay_snapshot_id=custom_overlay_snapshot_id,
            custom_overlay_version=custom_overlay_version,
            results=claim_responses,
        )
