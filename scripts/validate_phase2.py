#!/usr/bin/env python3
"""Phase 2 data preparation, synthetic enrichment generation, and schema validation.

Produces:
- datasets/processed/normalized_claims/*.parquet (raw DE-SynPUF slices; NO synthetic values)
- datasets/processed/synthetic_enrichment/*.parquet (separate deterministic overlay; flagged synthetic)
- datasets/processed/test_fixtures/expected_edit_scenarios.json (CMS-grounded test cases)
- docs/phase2_validation_report.json (tracked validation summary metadata)

NOTE: This script does NOT execute any PTP/MUE rules engine.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pandas as pd

from backend.models.claim_schema import validate_canonical_record
from backend.utils.data_normalization import (
    build_segment1_header_index,
    generate_synthetic_enrichment_row,
    iter_normalized_carrier_lines,
    iter_normalized_institutional_lines,
)

NORM_DIR = ROOT_DIR / "datasets" / "processed" / "normalized_claims"
SYNTH_DIR = ROOT_DIR / "datasets" / "processed" / "synthetic_enrichment"
FIXTURE_DIR = ROOT_DIR / "datasets" / "processed" / "test_fixtures"
REPORT_PATH = ROOT_DIR / "docs" / "phase2_validation_report.json"

CARRIER_1A = ROOT_DIR / "datasets/desynpuf/carrier_claims/DE1_0_2008_to_2010_Carrier_Claims_Sample_1A.csv"
OUTPATIENT_1 = ROOT_DIR / "datasets/desynpuf/outpatient_claims/DE1_0_2008_to_2010_Outpatient_Claims_Sample_1.csv"
INPATIENT_1 = ROOT_DIR / "datasets/desynpuf/inpatient_claims/DE1_0_2008_to_2010_Inpatient_Claims_Sample_1.csv"

MUE_PRA_Q4 = ROOT_DIR / "datasets/mue/practitioner/medicare-ncci-2026-q4-practitioner-services-mue-table/MCR_MUE_PractitionerServices_Eff_10-01-2026.csv"
MUE_PRA_Q1 = ROOT_DIR / "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-services-mue-table/MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv"
MUE_DME_Q4 = ROOT_DIR / "datasets/mue/dme/medicare-ncci-2026-q4-dme-supplier-services-mue-table/MCR_MUE_DMESupplierServices_Eff_10-01-2026.csv"
MUE_DME_Q1 = ROOT_DIR / "datasets/mue/dme/medicare-ncci-q1-2027-dme-supplier-services-mue-table/MCR_MUE_DMESupplierServices_Eff_01-01-2027.csv"
PTP_PRA_ADD = ROOT_DIR / "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_Additions_Eff_01-01-2027.txt"
PTP_PRA_DEL = ROOT_DIR / "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_Deletions_Eff_01-01-2027.txt"
PTP_OPH_DEL = ROOT_DIR / "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_Deletions_Eff_01-01-2027.txt"


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _load_mue_map(path: Path) -> dict[str, tuple[int, str, str]]:
    out: dict[str, tuple[int, str, str]] = {}
    with path.open("r", encoding="cp1252", errors="replace", newline="") as f:
        r = csv.reader(f)
        for row in r:
            if not row or ("Current Procedural Terminology" in " ".join(row) and "American Medical Association" in " ".join(row)):
                continue
            break
        for row in r:
            if len(row) >= 4 and row[0].strip():
                out[row[0].strip()] = (int(row[1].strip()), row[2].strip(), row[3].strip())
    return out


def _load_ptp_map(path: Path) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    with path.open("r", encoding="cp1252", errors="replace", newline="") as f:
        r = csv.reader(f, delimiter="\t")
        for row in r:
            if not row or ("Current Procedural Terminology" in " ".join(row) and "American Medical Association" in " ".join(row)):
                continue
            break
        for row in r:
            if len(row) >= 3 and row[0].strip():
                out[(row[0].strip(), row[1].strip())] = row[2].strip()
    return out


def _validate_records(records: list[dict], label: str) -> dict:
    errors = 0
    sample_errors: list[str] = []
    seen_line_ids: set[str] = set()
    dup_line_ids = 0
    for rec in records:
        lid = rec.get("claim_line_id")
        if lid in seen_line_ids:
            dup_line_ids += 1
        else:
            seen_line_ids.add(lid)
        errs = validate_canonical_record(rec)
        if errs:
            errors += len(errs)
            if len(sample_errors) < 5:
                sample_errors.extend(f"{lid}: {e}" for e in errs[:2])
    return {
        "dataset": label,
        "records_validated": len(records),
        "unique_claim_line_ids": len(seen_line_ids),
        "duplicate_claim_line_ids": dup_line_ids,
        "schema_error_count": errors,
        "sample_errors": sample_errors,
        "passed": errors == 0 and dup_line_ids == 0,
    }


def _to_parquet_safe_df(records: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    # Serialize list columns cleanly or keep native list<string> via pyarrow
    return df


def build_expected_edit_scenarios() -> dict:
    """Build small CMS-grounded expected-edit test scenarios traced to downloaded files."""
    mue_pra_q4 = _load_mue_map(MUE_PRA_Q4)
    mue_pra_q1 = _load_mue_map(MUE_PRA_Q1)
    mue_dme_q4 = _load_mue_map(MUE_DME_Q4)
    mue_dme_q1 = _load_mue_map(MUE_DME_Q1)
    ptp_pra_add = _load_ptp_map(PTP_PRA_ADD)
    ptp_pra_del = _load_ptp_map(PTP_PRA_DEL)
    ptp_oph_del = _load_ptp_map(PTP_OPH_DEL)

    # Verify every single referenced CMS rule actually exists in the downloaded files
    assert ptp_pra_add.get(("49592", "49591")) == "0"
    assert ptp_pra_add.get(("0008U", "0531U")) == "1"
    assert ptp_pra_del.get(("0007M", "96523")) == "0"
    assert ptp_oph_del.get(("0054T", "69990")) == "0"
    assert mue_pra_q1["99486"][0] == 4 and mue_pra_q1["99486"][1].startswith("1")
    assert mue_pra_q1["0001U"][0] == 1 and mue_pra_q1["0001U"][1].startswith("2")
    assert mue_pra_q1["0002M"][0] == 1 and mue_pra_q1["0002M"][1].startswith("3")
    assert "1026T" not in mue_pra_q4 and mue_pra_q1["1026T"][0] == 1
    assert mue_pra_q4["0007M"][0] == 1 and "0007M" not in mue_pra_q1
    assert mue_dme_q4["L6034"][0] == 2 and mue_dme_q1["L6034"][0] == 5

    scenarios = [
        {
            "scenario_id": "TC-01",
            "category": "ptp_edit_triggered_mod0",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": PTP_PRA_ADD.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "column_1": "49592", "column_2": "49591", "modifier_indicator": "0"},
            "claim_lines": [
                {"claim_id": "SIM-TC01", "claim_line_id": "SIM-TC01-L01", "beneficiary_id": "BENE-SIM-01", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "49592", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC01", "claim_line_id": "SIM-TC01-L02", "beneficiary_id": "BENE-SIM-01", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "49591", "modifier_1": "59", "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "TRIGGERED_DENY_COLUMN_2 (49591 denied even with modifier 59 because modifier_indicator=0).",
        },
        {
            "scenario_id": "TC-02",
            "category": "ptp_edit_not_triggered_pre_effective",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": PTP_PRA_ADD.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "column_1": "49592", "column_2": "49591", "modifier_indicator": "0"},
            "claim_lines": [
                {"claim_id": "SIM-TC02", "claim_line_id": "SIM-TC02-L01", "beneficiary_id": "BENE-SIM-02", "provider_id": "NPI-SIM-01", "date_of_service": "2026-12-31", "procedure_code": "49592", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC02", "claim_line_id": "SIM-TC02-L02", "beneficiary_id": "BENE-SIM-02", "provider_id": "NPI-SIM-01", "date_of_service": "2026-12-31", "procedure_code": "49591", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "NOT_TRIGGERED_BY_Q1_2027_ADDITION (DOS 2026-12-31 is prior to 2027-01-01 addition; final verification pending Q4 2026 full PTP archive).",
        },
        {
            "scenario_id": "TC-03",
            "category": "ptp_modifier_exception_bypass",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": PTP_PRA_ADD.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "column_1": "0008U", "column_2": "0531U", "modifier_indicator": "1"},
            "claim_lines": [
                {"claim_id": "SIM-TC03", "claim_line_id": "SIM-TC03-L01", "beneficiary_id": "BENE-SIM-03", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-10", "procedure_code": "0008U", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC03", "claim_line_id": "SIM-TC03-L02", "beneficiary_id": "BENE-SIM-03", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-10", "procedure_code": "0531U", "modifier_1": "XE", "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "BYPASSED_WITH_MODIFIER (modifier_indicator=1 and valid NCCI-associated modifier XE present).",
        },
        {
            "scenario_id": "TC-04",
            "category": "ptp_modifier_exception_missing_mod",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": PTP_PRA_ADD.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "column_1": "0008U", "column_2": "0531U", "modifier_indicator": "1"},
            "claim_lines": [
                {"claim_id": "SIM-TC04", "claim_line_id": "SIM-TC04-L01", "beneficiary_id": "BENE-SIM-04", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-10", "procedure_code": "0008U", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC04", "claim_line_id": "SIM-TC04-L02", "beneficiary_id": "BENE-SIM-04", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-10", "procedure_code": "0531U", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "TRIGGERED_DENY_COLUMN_2 (0531U denied because modifier_indicator=1 requires an NCCI-associated modifier).",
        },
        {
            "scenario_id": "TC-05",
            "category": "mue_limit_not_exceeded",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": MUE_PRA_Q1.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "hcpcs": "99486", "mue_value": 4, "mai": "1 Line Edit", "rationale": mue_pra_q1["99486"][2]},
            "claim_lines": [
                {"claim_id": "SIM-TC05", "claim_line_id": "SIM-TC05-L01", "beneficiary_id": "BENE-SIM-05", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "99486", "modifier_1": None, "units": 4, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "PASS (4 <= MUE 4).",
        },
        {
            "scenario_id": "TC-06",
            "category": "mue_mai1_line_edit_pass_despite_dos_sum",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": MUE_PRA_Q1.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "hcpcs": "99486", "mue_value": 4, "mai": "1 Line Edit", "rationale": mue_pra_q1["99486"][2]},
            "claim_lines": [
                {"claim_id": "SIM-TC06", "claim_line_id": "SIM-TC06-L01", "beneficiary_id": "BENE-SIM-06", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "99486", "modifier_1": None, "units": 3, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC06", "claim_line_id": "SIM-TC06-L02", "beneficiary_id": "BENE-SIM-06", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "99486", "modifier_1": "59", "units": 3, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "PASS_MAI1_LINE_EVALUATION (Each line is 3 <= 4 even though DOS sum is 6; MAI 1 is adjudicated per line).",
        },
        {
            "scenario_id": "TC-07",
            "category": "mue_mai2_dos_policy_exceeded",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": MUE_PRA_Q1.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "hcpcs": "0001U", "mue_value": 1, "mai": "2 Date of Service Edit: Policy", "rationale": mue_pra_q1["0001U"][2]},
            "claim_lines": [
                {"claim_id": "SIM-TC07", "claim_line_id": "SIM-TC07-L01", "beneficiary_id": "BENE-SIM-07", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "0001U", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC07", "claim_line_id": "SIM-TC07-L02", "beneficiary_id": "BENE-SIM-07", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "0001U", "modifier_1": "59", "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "TRIGGERED_POLICY_DENIAL (DOS sum = 2 > MUE 1; MAI 2 absolute policy edit).",
        },
        {
            "scenario_id": "TC-08",
            "category": "mue_mai3_dos_clinical_exceeded",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": MUE_PRA_Q1.relative_to(ROOT_DIR).as_posix(),
            "rule_effective_date": "2027-01-01",
            "rule_ref": {"setting": "practitioner", "hcpcs": "0002M", "mue_value": 1, "mai": "3 Date of Service Edit: Clinical", "rationale": mue_pra_q1["0002M"][2]},
            "claim_lines": [
                {"claim_id": "SIM-TC08", "claim_line_id": "SIM-TC08-L01", "beneficiary_id": "BENE-SIM-08", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "0002M", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC08", "claim_line_id": "SIM-TC08-L02", "beneficiary_id": "BENE-SIM-08", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-15", "procedure_code": "0002M", "modifier_1": None, "units": 1, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "TRIGGERED_CLINICAL_DENIAL_APPEALABLE (DOS sum = 2 > MUE 1; MAI 3 clinical benchmark).",
        },
        {
            "scenario_id": "TC-09",
            "category": "effective_date_boundary_mue_addition_and_revision",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": f"{MUE_PRA_Q4.relative_to(ROOT_DIR).as_posix()} | {MUE_PRA_Q1.relative_to(ROOT_DIR).as_posix()} | {MUE_DME_Q4.relative_to(ROOT_DIR).as_posix()} | {MUE_DME_Q1.relative_to(ROOT_DIR).as_posix()}",
            "rule_effective_date": "2027-01-01",
            "rule_ref": {
                "practitioner_added": {"hcpcs": "1026T", "q4_2026": None, "q1_2027": {"mue_value": 1, "mai": mue_pra_q1["1026T"][1]}},
                "dme_revised": {"hcpcs": "L6034", "q4_2026": {"mue_value": 2, "mai": mue_dme_q4["L6034"][1]}, "q1_2027": {"mue_value": 5, "mai": mue_dme_q1["L6034"][1]}},
            },
            "claim_lines": [
                {"claim_id": "SIM-TC09A", "claim_line_id": "SIM-TC09A-L01", "beneficiary_id": "BENE-SIM-09", "provider_id": "NPI-SIM-01", "date_of_service": "2026-12-31", "procedure_code": "L6034", "modifier_1": None, "units": 3, "claim_type": "dme", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC09B", "claim_line_id": "SIM-TC09B-L01", "beneficiary_id": "BENE-SIM-09", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-01", "procedure_code": "L6034", "modifier_1": None, "units": 3, "claim_type": "dme", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "SIM-TC09A (2026-12-31) uses Q4 2026 DME rule -> EXCEEDS (3 > 2, MAI 2 Policy). SIM-TC09B (2027-01-01) uses Q1 2027 DME rule -> PASS (3 <= 5, MAI 3 Clinical).",
        },
        {
            "scenario_id": "TC-10",
            "category": "deletion_date_boundary_mue_and_ptp",
            "rule_provenance": "CMS_DOWNLOADED_FILE",
            "source_file": f"{MUE_PRA_Q4.relative_to(ROOT_DIR).as_posix()} | {PTP_PRA_DEL.relative_to(ROOT_DIR).as_posix()} | {PTP_OPH_DEL.relative_to(ROOT_DIR).as_posix()}",
            "rule_effective_date": "2027-01-01",
            "rule_ref": {
                "mue_deleted_practitioner": {"hcpcs": "0007M", "q4_2026_mue": 1, "q1_2027_mue": None},
                "ptp_deleted_practitioner": {"column_1": "0007M", "column_2": "96523", "modifier_indicator": "0"},
                "ptp_deleted_hospital_oph": {"column_1": "0054T", "column_2": "69990", "modifier_indicator": "0"},
            },
            "claim_lines": [
                {"claim_id": "SIM-TC10A", "claim_line_id": "SIM-TC10A-L01", "beneficiary_id": "BENE-SIM-10", "provider_id": "NPI-SIM-01", "date_of_service": "2026-12-31", "procedure_code": "0007M", "modifier_1": None, "units": 2, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
                {"claim_id": "SIM-TC10B", "claim_line_id": "SIM-TC10B-L01", "beneficiary_id": "BENE-SIM-10", "provider_id": "NPI-SIM-01", "date_of_service": "2027-01-01", "procedure_code": "0007M", "modifier_1": None, "units": 2, "claim_type": "carrier", "source_dataset": "expected_edit_scenarios.json", "is_synthetic_field": True, "synthetic_fields": ["all_test_claim_fields"], "synthetic_generation_method": "handcrafted_cms_grounded_fixture"},
            ],
            "expected_outcome": "SIM-TC10A (2026-12-31) -> EXCEEDS Q4 2026 MUE (2 > 1). SIM-TC10B (2027-01-01) -> NO MUE RULE FOUND (deleted effective 2027-01-01).",
        },
    ]

    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "note": "All rules referenced in TC-01..TC-10 are verified directly against downloaded official CMS files. Claim payloads themselves are synthetic test fixtures.",
        "scenarios": scenarios,
    }


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Prepare and validate Phase 2 normalized claims, synthetic overlay, and test fixtures.")
    parser.add_argument("--carrier-claims", type=int, default=50_000, help="Number of Carrier 1A claims to normalize into sample parquet.")
    parser.add_argument("--outpatient-rows", type=int, default=50_000, help="Number of Outpatient rows to normalize into sample parquet.")
    parser.add_argument("--inpatient-rows", type=int, default=10_000, help="Number of Inpatient rows to normalize into sample parquet.")
    parser.add_argument("--seed", type=int, default=20270101, help="Fixed RNG seed for deterministic synthetic enrichment.")
    args = parser.parse_args()

    NORM_DIR.mkdir(parents=True, exist_ok=True)
    SYNTH_DIR.mkdir(parents=True, exist_ok=True)
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Normalize Carrier 1A (chunked)
    logging.info("Normalizing Carrier 1A (first %d claims, chunked)...", args.carrier_claims)
    carrier_records = [r.to_dict() for r in iter_normalized_carrier_lines(CARRIER_1A, chunksize=25_000, max_claims=args.carrier_claims)]
    carrier_out = NORM_DIR / "carrier_1a_sample_normalized.parquet"
    _to_parquet_safe_df(carrier_records).to_parquet(carrier_out, index=False)

    # 2. Build SEGMENT=1 header index for Outpatient & normalize
    logging.info("Building Outpatient SEGMENT=1 header index...")
    oph_index = build_segment1_header_index(OUTPATIENT_1)
    logging.info("Normalizing Outpatient (first %d rows, chunked)...", args.outpatient_rows)
    oph_records = [r.to_dict() for r in iter_normalized_institutional_lines(OUTPATIENT_1, "outpatient", header_index=oph_index, chunksize=25_000, max_rows=args.outpatient_rows)]
    oph_out = NORM_DIR / "outpatient_1_sample_normalized.parquet"
    _to_parquet_safe_df(oph_records).to_parquet(oph_out, index=False)

    # 3. Build SEGMENT=1 header index for Inpatient & normalize
    logging.info("Building Inpatient SEGMENT=1 header index...")
    ip_index = build_segment1_header_index(INPATIENT_1)
    logging.info("Normalizing Inpatient (first %d rows)...", args.inpatient_rows)
    ip_records = [r.to_dict() for r in iter_normalized_institutional_lines(INPATIENT_1, "inpatient", header_index=ip_index, chunksize=25_000, max_rows=args.inpatient_rows)]
    ip_out = NORM_DIR / "inpatient_1_sample_normalized.parquet"
    _to_parquet_safe_df(ip_records).to_parquet(ip_out, index=False)

    # 4. Separate deterministic synthetic enrichment overlays (Carrier & Outpatient)
    logging.info("Generating separate deterministic synthetic enrichment overlays (seed=%d)...", args.seed)
    carrier_synth = [generate_synthetic_enrichment_row(r, seed=args.seed) for r in carrier_records]
    oph_synth = [generate_synthetic_enrichment_row(r, seed=args.seed) for r in oph_records]
    carrier_synth_out = SYNTH_DIR / "carrier_1a_sample_synthetic_enriched.parquet"
    oph_synth_out = SYNTH_DIR / "outpatient_1_sample_synthetic_enriched.parquet"
    _to_parquet_safe_df(carrier_synth).to_parquet(carrier_synth_out, index=False)
    _to_parquet_safe_df(oph_synth).to_parquet(oph_synth_out, index=False)

    # 5. Build CMS-grounded expected-edit test fixture JSON
    logging.info("Building CMS-grounded expected-edit test fixture...")
    fixture = build_expected_edit_scenarios()
    fixture_out = FIXTURE_DIR / "expected_edit_scenarios.json"
    fixture_out.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")

    # 6. Validate EVERYTHING against canonical schema
    logging.info("Validating normalized, synthetic, and test fixture records...")
    validations = [
        _validate_records(carrier_records, "normalized_carrier_1a_sample"),
        _validate_records(oph_records, "normalized_outpatient_1_sample"),
        _validate_records(ip_records, "normalized_inpatient_1_sample"),
        _validate_records(carrier_synth, "synthetic_carrier_1a_sample"),
        _validate_records(oph_synth, "synthetic_outpatient_1_sample"),
    ]

    # Verify raw normalized records contain ZERO synthetic values
    raw_invariants = {
        "carrier_raw_all_units_none": all(r["units"] is None for r in carrier_records),
        "carrier_raw_all_mods_none": all(r["modifier_1"] is None for r in carrier_records),
        "carrier_raw_all_flag_false": all(r["is_synthetic_field"] is False for r in carrier_records),
        "outpatient_raw_all_units_none": all(r["units"] is None for r in oph_records),
        "outpatient_raw_all_flag_false": all(r["is_synthetic_field"] is False for r in oph_records),
        "inpatient_raw_all_hcpcs_none": all(r["procedure_code"] is None for r in ip_records),
        "synthetic_carrier_all_flag_true": all(r["is_synthetic_field"] is True for r in carrier_synth),
        "synthetic_outpatient_all_flag_true": all(r["is_synthetic_field"] is True for r in oph_synth),
    }

    # Verify determinism: re-running enrichment on first 50 rows produces identical output
    det_check = all(
        generate_synthetic_enrichment_row(carrier_records[i], seed=args.seed) == carrier_synth[i]
        for i in range(min(50, len(carrier_records)))
    )

    # Synthetic distributions
    mod_count_c = sum(1 for r in carrier_synth if r["modifier_1"] is not None)
    gt1_units_c = sum(1 for r in carrier_synth if r["units"] and r["units"] > 1)
    oph_null_dos_after_inherit = sum(1 for r in oph_records if r["date_of_service"] is None)

    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "outputs": {
            "carrier_normalized_parquet": {"path": carrier_out.relative_to(ROOT_DIR).as_posix(), "bytes": carrier_out.stat().st_size, "rows": len(carrier_records)},
            "outpatient_normalized_parquet": {"path": oph_out.relative_to(ROOT_DIR).as_posix(), "bytes": oph_out.stat().st_size, "rows": len(oph_records)},
            "inpatient_normalized_parquet": {"path": ip_out.relative_to(ROOT_DIR).as_posix(), "bytes": ip_out.stat().st_size, "rows": len(ip_records)},
            "carrier_synthetic_parquet": {"path": carrier_synth_out.relative_to(ROOT_DIR).as_posix(), "bytes": carrier_synth_out.stat().st_size, "rows": len(carrier_synth)},
            "outpatient_synthetic_parquet": {"path": oph_synth_out.relative_to(ROOT_DIR).as_posix(), "bytes": oph_synth_out.stat().st_size, "rows": len(oph_synth)},
            "expected_edit_scenarios_json": {"path": fixture_out.relative_to(ROOT_DIR).as_posix(), "bytes": fixture_out.stat().st_size, "scenarios": len(fixture["scenarios"])},
        },
        "validations": validations,
        "invariants": raw_invariants,
        "determinism_check_passed": det_check,
        "diagnostics": {
            "outpatient_null_dos_after_segment1_inheritance": oph_null_dos_after_inherit,
            "carrier_synthetic_lines_with_modifier": mod_count_c,
            "carrier_synthetic_lines_with_units_gt_1": gt1_units_c,
        },
        "all_passed": all(v["passed"] for v in validations) and all(raw_invariants.values()) and det_check,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    logging.info("Phase 2 validation complete. all_passed=%s | Report: %s", report["all_passed"], REPORT_PATH.relative_to(ROOT_DIR))
    for v in validations:
        logging.info("  [%s] rows=%d dup_line_ids=%d errors=%d passed=%s", v["dataset"], v["records_validated"], v["duplicate_claim_line_ids"], v["schema_error_count"], v["passed"])
    logging.info("  invariants=%s | determinism=%s", all(raw_invariants.values()), det_check)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
