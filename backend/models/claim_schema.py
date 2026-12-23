"""Canonical claim-line schema definitions for PS3 High-Throughput Rules Engine.

NOTE: This module defines ONLY the data contract, provenance metadata, and
schema-level validation helpers. It does NOT implement any PTP/MUE rule
evaluation logic.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Literal

ClaimType = Literal["carrier", "outpatient", "inpatient", "dme"]

# Allowed canonical values (empty string / None handled explicitly)
VALID_CLAIM_TYPES: frozenset[str] = frozenset({"carrier", "outpatient", "inpatient", "dme"})


@dataclass(frozen=True)
class FieldMetadata:
    """Documents mapping and governance for one canonical claim-line field."""

    name: str
    data_type: str
    nullable: bool
    carrier_source: str
    outpatient_source: str
    inpatient_source: str
    transformation: str
    directly_available: str  # "yes" | "derived" | "partial" | "no"
    requires_synthetic_if_needed: bool
    ptp_requirement: str  # "mandatory" | "conditional" | "recommended" | "optional"
    mue_requirement: str  # "mandatory" | "conditional" | "recommended" | "optional"


CANONICAL_FIELD_CATALOG: tuple[FieldMetadata, ...] = (
    FieldMetadata(
        name="claim_id",
        data_type="str",
        nullable=False,
        carrier_source="CLM_ID",
        outpatient_source="CLM_ID",
        inpatient_source="CLM_ID",
        transformation="Strip whitespace; preserve as string to avoid integer precision/leading-zero loss.",
        directly_available="yes",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="claim_line_id",
        data_type="str",
        nullable=False,
        carrier_source="Derived from CLM_ID + line index (1..13)",
        outpatient_source="Derived from CLM_ID + SEGMENT + line index (1..45)",
        inpatient_source="Derived from CLM_ID + SEGMENT + line index (or ICD-9-CM placeholder if needed)",
        transformation="Carrier: '{CLM_ID}-L{idx:02d}'. Outpatient/Inpatient: '{CLM_ID}-S{SEGMENT}-L{idx:02d}'.",
        directly_available="derived",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="beneficiary_id",
        data_type="str",
        nullable=False,
        carrier_source="DESYNPUF_ID",
        outpatient_source="DESYNPUF_ID",
        inpatient_source="DESYNPUF_ID",
        transformation="Strip whitespace; retain synthetic CMS beneficiary key for cross-claim DOS aggregation.",
        directly_available="yes",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="segment_number",
        data_type="int | None",
        nullable=True,
        carrier_source="N/A (not present)",
        outpatient_source="SEGMENT",
        inpatient_source="SEGMENT",
        transformation="Cast integer for institutional continuation segments; None for Carrier claims.",
        directly_available="partial",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="provider_id",
        data_type="str | None",
        nullable=True,
        carrier_source="PRF_PHYSN_NPI_{i}",
        outpatient_source="PRVDR_NUM (fallback: AT_PHYSN_NPI / OP_PHYSN_NPI)",
        inpatient_source="PRVDR_NUM (fallback: AT_PHYSN_NPI / OP_PHYSN_NPI)",
        transformation="Strip whitespace; preserve leading zeros. Carrier uses line-level performing NPI.",
        directly_available="yes",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="date_of_service",
        data_type="str | None (YYYY-MM-DD)",
        nullable=True,
        carrier_source="CLM_FROM_DT (proxy for missing line DOS)",
        outpatient_source="CLM_FROM_DT (proxy for missing line DOS)",
        inpatient_source="CLM_FROM_DT (proxy for missing line DOS)",
        transformation="Convert YYYYMMDD to ISO-8601 YYYY-MM-DD; keep None when source is blank.",
        directly_available="partial",
        requires_synthetic_if_needed=True,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="claim_from_date",
        data_type="str | None (YYYY-MM-DD)",
        nullable=True,
        carrier_source="CLM_FROM_DT",
        outpatient_source="CLM_FROM_DT",
        inpatient_source="CLM_FROM_DT",
        transformation="Convert YYYYMMDD to ISO-8601 YYYY-MM-DD; None if blank.",
        directly_available="yes",
        requires_synthetic_if_needed=False,
        ptp_requirement="recommended",
        mue_requirement="recommended",
    ),
    FieldMetadata(
        name="claim_thru_date",
        data_type="str | None (YYYY-MM-DD)",
        nullable=True,
        carrier_source="CLM_THRU_DT",
        outpatient_source="CLM_THRU_DT",
        inpatient_source="CLM_THRU_DT",
        transformation="Convert YYYYMMDD to ISO-8601 YYYY-MM-DD; None if blank.",
        directly_available="yes",
        requires_synthetic_if_needed=False,
        ptp_requirement="recommended",
        mue_requirement="recommended",
    ),
    FieldMetadata(
        name="procedure_code",
        data_type="str | None",
        nullable=True,
        carrier_source="HCPCS_CD_{i} (i=1..13)",
        outpatient_source="HCPCS_CD_{i} (i=1..45; slot 45 is 100% null in Sample 1)",
        inpatient_source="HCPCS_CD_{i} (100% null in Sample 1; ICD9_PRCDR_CD_* stored separately)",
        transformation="Strip whitespace and uppercase. Emit line only when HCPCS_CD_{i} is non-empty.",
        directly_available="partial",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="modifier_1",
        data_type="str | None",
        nullable=True,
        carrier_source="NOT PRESENT IN DE-SYNPUF",
        outpatient_source="NOT PRESENT IN DE-SYNPUF",
        inpatient_source="NOT PRESENT IN DE-SYNPUF",
        transformation="Always None in normalized raw claims. Populated only in separate synthetic enrichment.",
        directly_available="no",
        requires_synthetic_if_needed=True,
        ptp_requirement="conditional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="modifier_2",
        data_type="str | None",
        nullable=True,
        carrier_source="NOT PRESENT IN DE-SYNPUF",
        outpatient_source="NOT PRESENT IN DE-SYNPUF",
        inpatient_source="NOT PRESENT IN DE-SYNPUF",
        transformation="Always None in normalized raw claims. Populated only in separate synthetic enrichment.",
        directly_available="no",
        requires_synthetic_if_needed=True,
        ptp_requirement="conditional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="modifier_3",
        data_type="str | None",
        nullable=True,
        carrier_source="NOT PRESENT IN DE-SYNPUF",
        outpatient_source="NOT PRESENT IN DE-SYNPUF",
        inpatient_source="NOT PRESENT IN DE-SYNPUF",
        transformation="Always None in normalized raw claims.",
        directly_available="no",
        requires_synthetic_if_needed=True,
        ptp_requirement="conditional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="modifier_4",
        data_type="str | None",
        nullable=True,
        carrier_source="NOT PRESENT IN DE-SYNPUF",
        outpatient_source="NOT PRESENT IN DE-SYNPUF",
        inpatient_source="NOT PRESENT IN DE-SYNPUF",
        transformation="Always None in normalized raw claims.",
        directly_available="no",
        requires_synthetic_if_needed=True,
        ptp_requirement="conditional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="units",
        data_type="int | None",
        nullable=True,
        carrier_source="NOT PRESENT IN DE-SYNPUF",
        outpatient_source="NOT PRESENT IN DE-SYNPUF",
        inpatient_source="NOT PRESENT IN DE-SYNPUF",
        transformation="Always None in normalized raw claims. Populated only in separate synthetic enrichment.",
        directly_available="no",
        requires_synthetic_if_needed=True,
        ptp_requirement="optional",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="diagnosis_codes",
        data_type="list[str]",
        nullable=False,
        carrier_source="LINE_ICD9_DGNS_CD_{i} + ICD9_DGNS_CD_1..8",
        outpatient_source="ICD9_DGNS_CD_1..10 (plus ADMTNG_ICD9_DGNS_CD)",
        inpatient_source="ICD9_DGNS_CD_1..10 (plus ADMTNG_ICD9_DGNS_CD)",
        transformation="Deduplicated ordered list of non-empty ICD-9-CM diagnosis codes (no dots removed/added).",
        directly_available="yes",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="icd9_procedure_codes",
        data_type="list[str]",
        nullable=False,
        carrier_source="N/A (not present)",
        outpatient_source="ICD9_PRCDR_CD_1..6",
        inpatient_source="ICD9_PRCDR_CD_1..6",
        transformation="Ordered list of non-empty ICD-9-CM inpatient/outpatient procedure codes.",
        directly_available="partial",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="place_of_service",
        data_type="str | None",
        nullable=True,
        carrier_source="NOT PRESENT IN DE-SYNPUF",
        outpatient_source="NOT PRESENT IN DE-SYNPUF",
        inpatient_source="NOT PRESENT IN DE-SYNPUF",
        transformation="Always None in normalized raw claims; setting is tracked via claim_type instead.",
        directly_available="no",
        requires_synthetic_if_needed=True,
        ptp_requirement="recommended",
        mue_requirement="recommended",
    ),
    FieldMetadata(
        name="claim_type",
        data_type="str (Literal)",
        nullable=False,
        carrier_source="Inferred from source dataset ('carrier')",
        outpatient_source="Inferred from source dataset ('outpatient')",
        inpatient_source="Inferred from source dataset ('inpatient')",
        transformation="Lowercase enum: 'carrier' | 'outpatient' | 'inpatient' | 'dme'.",
        directly_available="derived",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="line_allowed_amount",
        data_type="float | None",
        nullable=True,
        carrier_source="LINE_ALOWD_CHRG_AMT_{i}",
        outpatient_source="N/A (claim-level CLM_PMT_AMT only)",
        inpatient_source="N/A (claim-level CLM_PMT_AMT only)",
        transformation="Parse decimal float if present; None otherwise.",
        directly_available="partial",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="line_paid_amount",
        data_type="float | None",
        nullable=True,
        carrier_source="LINE_NCH_PMT_AMT_{i}",
        outpatient_source="N/A (claim-level CLM_PMT_AMT only)",
        inpatient_source="N/A (claim-level CLM_PMT_AMT only)",
        transformation="Parse decimal float if present; None otherwise.",
        directly_available="partial",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="claim_paid_amount",
        data_type="float | None",
        nullable=True,
        carrier_source="N/A (line-level amounts provided)",
        outpatient_source="CLM_PMT_AMT",
        inpatient_source="CLM_PMT_AMT",
        transformation="Parse decimal float if present; None otherwise.",
        directly_available="partial",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
    FieldMetadata(
        name="source_dataset",
        data_type="str",
        nullable=False,
        carrier_source="Source CSV filename",
        outpatient_source="Source CSV filename",
        inpatient_source="Source CSV filename",
        transformation="Original CMS CSV basename for lineage and auditability.",
        directly_available="derived",
        requires_synthetic_if_needed=False,
        ptp_requirement="recommended",
        mue_requirement="recommended",
    ),
    FieldMetadata(
        name="is_synthetic_field",
        data_type="bool",
        nullable=False,
        carrier_source="Derived provenance flag",
        outpatient_source="Derived provenance flag",
        inpatient_source="Derived provenance flag",
        transformation="False for normalized raw claims; True if any field was synthetically enriched.",
        directly_available="derived",
        requires_synthetic_if_needed=False,
        ptp_requirement="mandatory",
        mue_requirement="mandatory",
    ),
    FieldMetadata(
        name="synthetic_fields",
        data_type="list[str]",
        nullable=False,
        carrier_source="Derived provenance metadata",
        outpatient_source="Derived provenance metadata",
        inpatient_source="Derived provenance metadata",
        transformation="Empty list for raw normalized claims; lists enriched field names in synthetic outputs.",
        directly_available="derived",
        requires_synthetic_if_needed=False,
        ptp_requirement="recommended",
        mue_requirement="recommended",
    ),
    FieldMetadata(
        name="synthetic_generation_method",
        data_type="str | None",
        nullable=True,
        carrier_source="Derived provenance metadata",
        outpatient_source="Derived provenance metadata",
        inpatient_source="Derived provenance metadata",
        transformation="None for raw normalized claims; records method & seed for synthetic enrichment.",
        directly_available="derived",
        requires_synthetic_if_needed=False,
        ptp_requirement="optional",
        mue_requirement="optional",
    ),
)


@dataclass
class CanonicalClaimLine:
    """Normalized claim-line record ready for downstream rules-engine ingestion."""

    claim_id: str
    claim_line_id: str
    beneficiary_id: str
    provider_id: str | None
    date_of_service: str | None
    procedure_code: str | None
    claim_type: str
    source_dataset: str
    segment_number: int | None = None
    claim_from_date: str | None = None
    claim_thru_date: str | None = None
    modifier_1: str | None = None
    modifier_2: str | None = None
    modifier_3: str | None = None
    modifier_4: str | None = None
    units: int | None = None
    diagnosis_codes: list[str] = field(default_factory=list)
    icd9_procedure_codes: list[str] = field(default_factory=list)
    place_of_service: str | None = None
    line_allowed_amount: float | None = None
    line_paid_amount: float | None = None
    claim_paid_amount: float | None = None
    is_synthetic_field: bool = False
    synthetic_fields: list[str] = field(default_factory=list)
    synthetic_generation_method: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_valid_iso_date(value: str | None) -> bool:
    if value is None:
        return True
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_canonical_record(record: dict[str, Any]) -> list[str]:
    """Validate a single canonical claim-line dict; returns list of error strings."""
    errors: list[str] = []

    for req_key in ("claim_id", "claim_line_id", "beneficiary_id", "claim_type", "source_dataset"):
        val = record.get(req_key)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"Missing or empty required string field: {req_key}")

    if record.get("claim_type") not in VALID_CLAIM_TYPES:
        errors.append(f"Invalid claim_type: {record.get('claim_type')!r}")

    for dt_key in ("date_of_service", "claim_from_date", "claim_thru_date"):
        if not _is_valid_iso_date(record.get(dt_key)):
            errors.append(f"Invalid ISO date (expected YYYY-MM-DD) for {dt_key}: {record.get(dt_key)!r}")

    units = record.get("units")
    if units is not None:
        if isinstance(units, bool) or not isinstance(units, int) or units < 0:
            errors.append(f"Invalid units (expected non-negative int or None): {units!r}")

    for mod_key in ("modifier_1", "modifier_2", "modifier_3", "modifier_4"):
        mv = record.get(mod_key)
        if mv is not None and (not isinstance(mv, str) or len(mv.strip()) != 2):
            errors.append(f"Invalid modifier format for {mod_key}: {mv!r}")

    if not isinstance(record.get("diagnosis_codes"), list):
        errors.append("diagnosis_codes must be a list")

    if not isinstance(record.get("is_synthetic_field"), bool):
        errors.append("is_synthetic_field must be a bool")

    if record.get("is_synthetic_field") is False:
        if record.get("synthetic_fields"):
            errors.append("is_synthetic_field is False but synthetic_fields is non-empty")
        if record.get("synthetic_generation_method") is not None:
            errors.append("is_synthetic_field is False but synthetic_generation_method is set")
    elif record.get("is_synthetic_field") is True:
        if not record.get("synthetic_fields"):
            errors.append("is_synthetic_field is True but synthetic_fields is empty")
        if not record.get("synthetic_generation_method"):
            errors.append("is_synthetic_field is True but synthetic_generation_method is missing")

    return errors
