"""Chunked DE-SynPUF normalization and separated synthetic enrichment utilities.

IMPORTANT:
- Never modifies original CMS source files under datasets/desynpuf/.
- Never fabricates missing source fields inside normalized_claims outputs.
- Synthetic enrichment (units, modifiers, line-level DOS) is written strictly to a
  separate dataset with deterministic RNG seeding and explicit provenance flags.
- Does NOT implement any PTP or MUE rule evaluation engine.
"""

from __future__ import annotations

import hashlib
import logging
import random
from pathlib import Path
from typing import Iterator

import pandas as pd

from backend.models.claim_schema import CanonicalClaimLine

LOGGER = logging.getLogger(__name__)


def format_cms_date(raw: object) -> str | None:
    """Convert YYYYMMDD string to ISO YYYY-MM-DD; return None if blank/missing."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return None


def _clean_str(raw: object) -> str | None:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip()
    return s if s else None


def _clean_float(raw: object) -> float | None:
    s = _clean_str(raw)
    if s is None:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _dedupe_codes(values: list[object]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        c = _clean_str(v)
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def build_segment1_header_index(csv_path: Path, chunksize: int = 100_000) -> dict[str, tuple[str | None, str | None, str | None]]:
    """First-pass index mapping CLM_ID -> (from_dt, thru_dt, prvdr_num) from SEGMENT=1.

    CMS Outpatient/Inpatient Sample 1 files contain SEGMENT=2 continuation rows with
    100% blank CLM_FROM_DT/CLM_THRU_DT, and SEGMENT=2 may appear BEFORE SEGMENT=1.
    """
    index: dict[str, tuple[str | None, str | None, str | None]] = {}
    for chunk in pd.read_csv(
        csv_path,
        usecols=["CLM_ID", "SEGMENT", "CLM_FROM_DT", "CLM_THRU_DT", "PRVDR_NUM"],
        dtype=str,
        chunksize=chunksize,
    ):
        seg1 = chunk[chunk["SEGMENT"] == "1"]
        for clm_id, from_dt, thru_dt, prvdr in seg1[
            ["CLM_ID", "CLM_FROM_DT", "CLM_THRU_DT", "PRVDR_NUM"]
        ].itertuples(index=False, name=None):
            cid = _clean_str(clm_id)
            if cid:
                index[cid] = (format_cms_date(from_dt), format_cms_date(thru_dt), _clean_str(prvdr))
    return index


def iter_normalized_carrier_lines(
    csv_path: Path,
    chunksize: int = 50_000,
    max_claims: int | None = None,
) -> Iterator[CanonicalClaimLine]:
    """Stream DE-SynPUF Carrier Claims CSV into CanonicalClaimLine records.

    Emits one record per non-empty HCPCS_CD_{1..13} slot. Missing modifiers,
    units, line-level DOS, and POS remain None; is_synthetic_field is always False.
    """
    hcpcs_cols = [f"HCPCS_CD_{i}" for i in range(1, 14)]
    npi_cols = [f"PRF_PHYSN_NPI_{i}" for i in range(1, 14)]
    line_dx_cols = [f"LINE_ICD9_DGNS_CD_{i}" for i in range(1, 14)]
    clm_dx_cols = [f"ICD9_DGNS_CD_{i}" for i in range(1, 9)]
    alowd_cols = [f"LINE_ALOWD_CHRG_AMT_{i}" for i in range(1, 14)]
    pmt_cols = [f"LINE_NCH_PMT_AMT_{i}" for i in range(1, 14)]
    base_cols = ["DESYNPUF_ID", "CLM_ID", "CLM_FROM_DT", "CLM_THRU_DT"]

    usecols = base_cols + clm_dx_cols + npi_cols + hcpcs_cols + alowd_cols + pmt_cols + line_dx_cols
    source_name = csv_path.name
    claims_seen = 0

    for chunk in pd.read_csv(
        csv_path,
        usecols=usecols,
        dtype=str,
        chunksize=chunksize,
        nrows=max_claims,
    ):
        for row in chunk.to_dict(orient="records"):
            claims_seen += 1
            bene_id = _clean_str(row.get("DESYNPUF_ID")) or ""
            claim_id = _clean_str(row.get("CLM_ID")) or ""
            from_dt = format_cms_date(row.get("CLM_FROM_DT"))
            thru_dt = format_cms_date(row.get("CLM_THRU_DT"))
            clm_dx = [row.get(c) for c in clm_dx_cols]

            for idx in range(1, 14):
                hcpcs = _clean_str(row.get(f"HCPCS_CD_{idx}"))
                if not hcpcs:
                    continue
                dx_codes = _dedupe_codes([row.get(f"LINE_ICD9_DGNS_CD_{idx}")] + clm_dx)
                yield CanonicalClaimLine(
                    claim_id=claim_id,
                    claim_line_id=f"{claim_id}-L{idx:02d}",
                    beneficiary_id=bene_id,
                    provider_id=_clean_str(row.get(f"PRF_PHYSN_NPI_{idx}")),
                    date_of_service=from_dt,
                    procedure_code=hcpcs.upper(),
                    claim_type="carrier",
                    source_dataset=source_name,
                    segment_number=None,
                    claim_from_date=from_dt,
                    claim_thru_date=thru_dt,
                    diagnosis_codes=dx_codes,
                    line_allowed_amount=_clean_float(row.get(f"LINE_ALOWD_CHRG_AMT_{idx}")),
                    line_paid_amount=_clean_float(row.get(f"LINE_NCH_PMT_AMT_{idx}")),
                    is_synthetic_field=False,
                )


def iter_normalized_institutional_lines(
    csv_path: Path,
    claim_type: str,
    header_index: dict[str, tuple[str | None, str | None, str | None]] | None = None,
    chunksize: int = 50_000,
    max_rows: int | None = None,
) -> Iterator[CanonicalClaimLine]:
    """Stream DE-SynPUF Outpatient or Inpatient CSV into CanonicalClaimLine records.

    For Outpatient rows, emits one record per non-empty HCPCS_CD_{1..45} slot.
    For Inpatient rows (where HCPCS_CD_1..45 are 100% null in Sample 1), emits one
    claim-level record with procedure_code=None and icd9_procedure_codes populated.
    """
    if claim_type not in ("outpatient", "inpatient"):
        raise ValueError(f"Unsupported institutional claim_type: {claim_type}")

    if header_index is None:
        header_index = build_segment1_header_index(csv_path, chunksize=max(chunksize, 100_000))

    hcpcs_cols = [f"HCPCS_CD_{i}" for i in range(1, 46)]
    dx_cols = ["ADMTNG_ICD9_DGNS_CD"] + [f"ICD9_DGNS_CD_{i}" for i in range(1, 11)]
    prcdr_cols = [f"ICD9_PRCDR_CD_{i}" for i in range(1, 7)]
    base_cols = ["DESYNPUF_ID", "CLM_ID", "SEGMENT", "CLM_FROM_DT", "CLM_THRU_DT", "PRVDR_NUM", "CLM_PMT_AMT", "AT_PHYSN_NPI"]
    usecols = base_cols + dx_cols + prcdr_cols + hcpcs_cols
    source_name = csv_path.name

    for chunk in pd.read_csv(
        csv_path,
        usecols=usecols,
        dtype=str,
        chunksize=chunksize,
        nrows=max_rows,
    ):
        for row in chunk.to_dict(orient="records"):
            bene_id = _clean_str(row.get("DESYNPUF_ID")) or ""
            claim_id = _clean_str(row.get("CLM_ID")) or ""
            seg_raw = _clean_str(row.get("SEGMENT"))
            seg_num = int(seg_raw) if seg_raw and seg_raw.isdigit() else 1

            from_dt = format_cms_date(row.get("CLM_FROM_DT"))
            thru_dt = format_cms_date(row.get("CLM_THRU_DT"))
            prvdr = _clean_str(row.get("PRVDR_NUM")) or _clean_str(row.get("AT_PHYSN_NPI"))

            # Inherit missing claim dates from SEGMENT=1 when available
            if (from_dt is None or thru_dt is None) and claim_id in header_index:
                s1_from, s1_thru, _s1_prvdr = header_index[claim_id]
                from_dt = from_dt or s1_from
                thru_dt = thru_dt or s1_thru

            dx_codes = _dedupe_codes([row.get(c) for c in dx_cols])
            icd_prcdrs = _dedupe_codes([row.get(c) for c in prcdr_cols])
            clm_pmt = _clean_float(row.get("CLM_PMT_AMT"))

            emitted_any = False
            for idx in range(1, 46):
                hcpcs = _clean_str(row.get(f"HCPCS_CD_{idx}"))
                if not hcpcs:
                    continue
                emitted_any = True
                yield CanonicalClaimLine(
                    claim_id=claim_id,
                    claim_line_id=f"{claim_id}-S{seg_num}-L{idx:02d}",
                    beneficiary_id=bene_id,
                    provider_id=prvdr,
                    date_of_service=from_dt,
                    procedure_code=hcpcs.upper(),
                    claim_type=claim_type,
                    source_dataset=source_name,
                    segment_number=seg_num,
                    claim_from_date=from_dt,
                    claim_thru_date=thru_dt,
                    diagnosis_codes=dx_codes,
                    icd9_procedure_codes=icd_prcdrs,
                    claim_paid_amount=clm_pmt,
                    is_synthetic_field=False,
                )

            if not emitted_any and claim_type == "inpatient":
                yield CanonicalClaimLine(
                    claim_id=claim_id,
                    claim_line_id=f"{claim_id}-S{seg_num}-L00",
                    beneficiary_id=bene_id,
                    provider_id=prvdr,
                    date_of_service=from_dt,
                    procedure_code=None,
                    claim_type=claim_type,
                    source_dataset=source_name,
                    segment_number=seg_num,
                    claim_from_date=from_dt,
                    claim_thru_date=thru_dt,
                    diagnosis_codes=dx_codes,
                    icd9_procedure_codes=icd_prcdrs,
                    claim_paid_amount=clm_pmt,
                    is_synthetic_field=False,
                )


def generate_synthetic_enrichment_row(
    record: dict,
    seed: int = 20270101,
    dos_shift_mode: str = "preserve_source_dos",
) -> dict:
    """Deterministically generate a SEPARATE synthetic enrichment overlay row.

    Does NOT mutate the input normalized record. Generates:
    - units: weighted distribution (85% = 1, 10% = 2, 3% = 3, 2% = 4..6)
    - modifier_1: intentionally sparse (90% None, 5% '59', 2% 'XE', 1% 'XP', 1% 'XS', 1% 'XU')
      solely for exercising modifier-bypass mechanics in throughput/integration tests,
      NOT claimed to be clinically valid for the underlying DE-SynPUF procedure.
    - place_of_service: inferred CMS-style code ('11' Office for carrier, '22' Outpatient Hospital
      for outpatient, '21' Inpatient Hospital for inpatient).
    """
    claim_line_id = record["claim_line_id"]
    digest = hashlib.sha256(f"{seed}:{claim_line_id}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))

    # Units (synthetic, non-clinical load-testing distribution)
    u_roll = rng.random()
    if u_roll < 0.85:
        units = 1
    elif u_roll < 0.95:
        units = 2
    elif u_roll < 0.98:
        units = 3
    else:
        units = rng.randint(4, 6)

    # Sparse NCCI modifier injection (NOT clinically validated — flagged synthetic!)
    m_roll = rng.random()
    if m_roll < 0.90:
        mod1 = None
    elif m_roll < 0.95:
        mod1 = "59"
    elif m_roll < 0.97:
        mod1 = "XE"
    elif m_roll < 0.98:
        mod1 = "XP"
    elif m_roll < 0.99:
        mod1 = "XS"
    else:
        mod1 = "XU"

    pos_map = {"carrier": "11", "outpatient": "22", "inpatient": "21", "dme": "12"}
    pos = pos_map.get(record["claim_type"])

    enriched_fields = ["units", "place_of_service"]
    if mod1 is not None:
        enriched_fields.append("modifier_1")

    # Optional DOS shift note (default preserves source DOS; shifting must be opt-in)
    dos_out = record["date_of_service"]
    if dos_shift_mode != "preserve_source_dos":
        raise ValueError(f"Unsupported dos_shift_mode: {dos_shift_mode}")

    method = f"sha256_seeded_v1(seed={seed},units=weighted_1_6,mod1=sparse_10pct_ncci_test,pos=claim_type_map,dos={dos_shift_mode})"

    out = dict(record)
    out["units"] = units
    out["modifier_1"] = mod1
    out["modifier_2"] = None
    out["modifier_3"] = None
    out["modifier_4"] = None
    out["place_of_service"] = pos
    out["date_of_service"] = dos_out
    out["is_synthetic_field"] = True
    out["synthetic_fields"] = enriched_fields
    out["synthetic_generation_method"] = method
    return out
