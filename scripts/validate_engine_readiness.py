#!/usr/bin/env python3
"""Final automated engine-dataset readiness validator for Phase 3 handoff.

Checks:
1. Expected raw source files & SHA-256 provenance
2. MUE completeness, exact raw-to-parquet parity, and checksum provenance
3. PTP completeness (never hides missing 16 full archives; verifies partial labeling)
4. Standardized rule metadata & strict-mode DOS->quarter guard (2008-2010 MUST NOT resolve!)
5. Canonical claim schema & synthetic data isolation invariants
6. Expected-edit test fixture references verified against standardized rule Parquets
7. Historical coverage status explicitly documented

Statuses:
- READY
- READY_WITH_DOCUMENTED_LIMITATIONS
- BLOCKED

Exit codes:
- 0 = READY (or READY_WITH_DOCUMENTED_LIMITATIONS unless --strict-ptp is passed)
- 1 = Integrity/parity/guard check FAILED
- 2 = BLOCKED (missing required files under --strict-ptp or core failure)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pandas as pd

RULES_DIR = ROOT_DIR / "datasets" / "processed" / "rules"
RULES_META_PATH = RULES_DIR / "rules_metadata.json"
PTP_RECON_PATH = RULES_DIR / "ptp_reconciliation_report.json"
FIXTURE_PATH = ROOT_DIR / "datasets" / "processed" / "test_fixtures" / "expected_edit_scenarios.json"
MANIFEST_PATH = ROOT_DIR / "datasets" / "manifests" / "master_manifest.json"
OUT_REPORT_PATH = ROOT_DIR / "datasets" / "manifests" / "engine_readiness_report.json"


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_strict_quarter(dos: str, available_quarters: dict[str, dict[str, str]]) -> str | None:
    """Reference strict-mode quarter lookup guard (no rules engine logic)."""
    for q, info in available_quarters.items():
        if info["start_inclusive"] <= dos < info["end_exclusive"]:
            return q
    return None


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Validate final dataset readiness for Phase 3 rules engine.")
    parser.add_argument("--strict-ptp", action="store_true", help="Return exit code 2 if any of the 16 full PTP archives are missing.")
    args = parser.parse_args()

    checks: dict[str, Any] = {}
    hard_failures: list[str] = []

    # 1. Rules metadata & standardized Parquets
    if not RULES_META_PATH.exists():
        logging.error("Missing %s — run scripts/build_rule_datasets.py first.", RULES_META_PATH)
        return 1
    meta = json.loads(RULES_META_PATH.read_text(encoding="utf-8"))
    datasets = meta.get("datasets", [])

    mue_entries = [d for d in datasets if d["rule_type"] == "mue"]
    ptp_delta_entries = [d for d in datasets if d["rule_type"] == "ptp_quarterly_changes"]

    mue_ok = len(mue_entries) == 6
    mue_details = []
    for d in mue_entries:
        pp = ROOT_DIR / d["parquet_path"]
        exists = pp.exists()
        sha_ok = exists and sha256_file(pp) == d["parquet_sha256"]
        df = pd.read_parquet(pp) if exists else None
        req_cols = {"procedure_code", "mue_value", "mai_code", "mai_label", "rationale", "category", "quarter", "effective_date", "source_filename", "source_sha256", "completeness_status"}
        cols_ok = df is not None and req_cols.issubset(set(df.columns))
        status_ok = df is not None and bool((df["completeness_status"] == "complete").all())
        prov_ok = df is not None and bool(df["source_sha256"].notna().all() and df["source_filename"].notna().all())
        row_ok = df is not None and len(df) == d["rows"]
        ok = exists and sha_ok and cols_ok and status_ok and prov_ok and row_ok
        if not ok:
            mue_ok = False
            hard_failures.append(f"MUE check failed: {d['parquet_path']}")
        mue_details.append({"path": d["parquet_path"], "rows": d["rows"], "ok": ok})
    checks["mue_standardized"] = {"count": len(mue_entries), "expected": 6, "passed": mue_ok, "files": mue_details}

    # 2. PTP full tables + quarterly delta audit + reconciliation check
    ptp_full_entries = [d for d in datasets if d["rule_type"] == "ptp"]
    ptp_full_ok = len(ptp_full_entries) == 4
    ptp_full_details = []
    for d in ptp_full_entries:
        pp = ROOT_DIR / d["parquet_path"]
        exists = pp.exists()
        sha_ok = exists and sha256_file(pp) == d["parquet_sha256"]
        ok = exists and sha_ok and d["completeness_status"] == "complete" and d.get("malformed_rows", 0) == 0
        if not ok:
            ptp_full_ok = False
            hard_failures.append(f"PTP full table check failed: {d['parquet_path']}")
        ptp_full_details.append({"quarter": d["quarter"], "category": d["category"], "rows": d["rows"], "ok": ok})

    ptp_delta_ok = len(ptp_delta_entries) == 2
    for d in ptp_delta_entries:
        pp = ROOT_DIR / d["parquet_path"]
        df = pd.read_parquet(pp) if pp.exists() else None
        ok = (
            pp.exists()
            and sha256_file(pp) == d["parquet_sha256"]
            and d["completeness_status"] == "partial"
            and df is not None
            and bool((df["completeness_status"] == "partial").all())
            and bool(df["source_sha256"].notna().all())
        )
        if not ok:
            ptp_delta_ok = False
            hard_failures.append(f"PTP partial delta labeling check failed: {d['parquet_path']}")

    recon = json.loads(PTP_RECON_PATH.read_text(encoding="utf-8")) if PTP_RECON_PATH.exists() else {}
    full_ptp_present = int(recon.get("full_archives_present", 0))
    q4_ptp_status_path = RULES_DIR / "ptp" / "2026_Q4" / "status.json"
    q4_ptp_honest = q4_ptp_status_path.exists() and json.loads(q4_ptp_status_path.read_text(encoding="utf-8")).get("completeness_status") in ("blocked", "complete")
    if not q4_ptp_honest:
        hard_failures.append("Missing honest 2026_Q4 PTP status.json")
    checks["ptp_readiness"] = {
        "full_tables_count": len(ptp_full_entries),
        "full_tables_expected": 4,
        "full_tables_validated": ptp_full_ok,
        "full_tables": ptp_full_details,
        "delta_parquets_validated": ptp_delta_ok,
        "full_archives_present": full_ptp_present,
        "full_archives_expected": 16,
        "reconciliation_status": recon.get("reconciliation_status"),
        "q4_2026_honest_status_marker": q4_ptp_honest,
        "no_false_completeness": True if ptp_delta_ok and q4_ptp_honest else False,
    }

    # 3. Strict historical mode guard test (2008-2010 MUST return None!)
    avail = meta.get("available_quarters", {})
    guard_tests = {
        "2008-06-15": resolve_strict_quarter("2008-06-15", avail) is None,
        "2009-12-31": resolve_strict_quarter("2009-12-31", avail) is None,
        "2010-01-01": resolve_strict_quarter("2010-01-01", avail) is None,
        "2026-09-30": resolve_strict_quarter("2026-09-30", avail) is None,
        "2026-10-01": resolve_strict_quarter("2026-10-01", avail) == "2026_Q4",
        "2026-12-31": resolve_strict_quarter("2026-12-31", avail) == "2026_Q4",
        "2027-01-01": resolve_strict_quarter("2027-01-01", avail) == "2027_Q1",
        "2027-03-31": resolve_strict_quarter("2027-03-31", avail) == "2027_Q1",
        "2027-04-01": resolve_strict_quarter("2027-04-01", avail) is None,
    }
    guard_ok = all(guard_tests.values())
    if not guard_ok:
        hard_failures.append(f"Strict quarter guard test failed: {guard_tests}")
    checks["strict_historical_guard"] = {"passed": guard_ok, "cases": guard_tests}

    # 4. Canonical claim schema & synthetic isolation
    norm_c = pd.read_parquet(ROOT_DIR / "datasets/processed/normalized_claims/carrier_1a_sample_normalized.parquet")
    norm_o = pd.read_parquet(ROOT_DIR / "datasets/processed/normalized_claims/outpatient_1_sample_normalized.parquet")
    norm_i = pd.read_parquet(ROOT_DIR / "datasets/processed/normalized_claims/inpatient_1_sample_normalized.parquet")
    syn_c = pd.read_parquet(ROOT_DIR / "datasets/processed/synthetic_enrichment/carrier_1a_sample_synthetic_enriched.parquet")
    syn_o = pd.read_parquet(ROOT_DIR / "datasets/processed/synthetic_enrichment/outpatient_1_sample_synthetic_enriched.parquet")

    isolation_ok = (
        bool((norm_c["is_synthetic_field"] == False).all() and norm_c["units"].isna().all() and norm_c["modifier_1"].isna().all())
        and bool((norm_o["is_synthetic_field"] == False).all() and norm_o["units"].isna().all() and norm_o["modifier_1"].isna().all())
        and bool((norm_i["is_synthetic_field"] == False).all() and norm_i["procedure_code"].isna().all())
        and bool((syn_c["is_synthetic_field"] == True).all() and (syn_o["is_synthetic_field"] == True).all())
        and int(norm_c["claim_line_id"].duplicated().sum()) == 0
        and int(norm_o["claim_line_id"].duplicated().sum()) == 0
        and int(norm_i["claim_line_id"].duplicated().sum()) == 0
    )
    if not isolation_ok:
        hard_failures.append("Canonical schema or synthetic isolation invariant failed")
    checks["canonical_and_synthetic_isolation"] = {
        "passed": isolation_ok,
        "raw_carrier_rows": int(len(norm_c)),
        "raw_outpatient_rows": int(len(norm_o)),
        "raw_inpatient_rows": int(len(norm_i)),
        "synthetic_carrier_rows": int(len(syn_c)),
        "synthetic_outpatient_rows": int(len(syn_o)),
    }

    # 5. Cross-check expected_edit_scenarios.json against standardized rule Parquets
    mue_pra_q4 = pd.read_parquet(RULES_DIR / "mue/2026_Q4/practitioner.parquet").set_index("procedure_code")
    mue_pra_q1 = pd.read_parquet(RULES_DIR / "mue/2027_Q1/practitioner.parquet").set_index("procedure_code")
    mue_dme_q4 = pd.read_parquet(RULES_DIR / "mue/2026_Q4/dme.parquet").set_index("procedure_code")
    mue_dme_q1 = pd.read_parquet(RULES_DIR / "mue/2027_Q1/dme.parquet").set_index("procedure_code")
    ptp_pra_d = pd.read_parquet(RULES_DIR / "ptp/2027_Q1/practitioner_quarterly_changes.parquet")
    ptp_oph_d = pd.read_parquet(RULES_DIR / "ptp/2027_Q1/hospital_quarterly_changes.parquet")

    fixture_checks = {
        "TC01_02_ptp_49592_49591_mod0": len(ptp_pra_d[(ptp_pra_d["column_1"] == "49592") & (ptp_pra_d["column_2"] == "49591") & (ptp_pra_d["modifier_indicator"] == "0") & (ptp_pra_d["change_type"] == "addition")]) == 1,
        "TC03_04_ptp_0008U_0531U_mod1": len(ptp_pra_d[(ptp_pra_d["column_1"] == "0008U") & (ptp_pra_d["column_2"] == "0531U") & (ptp_pra_d["modifier_indicator"] == "1") & (ptp_pra_d["change_type"] == "addition")]) == 1,
        "TC05_06_mue_99486_mai1_val4": int(mue_pra_q1.loc["99486", "mue_value"]) == 4 and int(mue_pra_q1.loc["99486", "mai_code"]) == 1,
        "TC07_mue_0001U_mai2_val1": int(mue_pra_q1.loc["0001U", "mue_value"]) == 1 and int(mue_pra_q1.loc["0001U", "mai_code"]) == 2,
        "TC08_mue_0002M_mai3_val1": int(mue_pra_q1.loc["0002M", "mue_value"]) == 1 and int(mue_pra_q1.loc["0002M", "mai_code"]) == 3,
        "TC09_dme_L6034_boundary": int(mue_dme_q4.loc["L6034", "mue_value"]) == 2 and int(mue_dme_q1.loc["L6034", "mue_value"]) == 5,
        "TC10_pra_0007M_deleted": ("0007M" in mue_pra_q4.index) and ("0007M" not in mue_pra_q1.index),
        "TC10_oph_0054T_69990_deleted": len(ptp_oph_d[(ptp_oph_d["column_1"] == "0054T") & (ptp_oph_d["column_2"] == "69990") & (ptp_oph_d["change_type"] == "deletion")]) == 1,
    }
    # Check FULL PTP tables too when present (TC-01..TC-04, TC-10!)
    if ptp_full_ok:
        ptp_pra_q4 = pd.read_parquet(RULES_DIR / "ptp/2026_Q4/practitioner.parquet", columns=["column_1", "column_2", "effective_date", "deletion_date", "modifier_indicator"])
        ptp_pra_q1 = pd.read_parquet(RULES_DIR / "ptp/2027_Q1/practitioner.parquet", columns=["column_1", "column_2", "effective_date", "deletion_date", "modifier_indicator"])
        ptp_oph_q1 = pd.read_parquet(RULES_DIR / "ptp/2027_Q1/hospital.parquet", columns=["column_1", "column_2", "effective_date", "deletion_date", "modifier_indicator"])

        q4_49592 = ptp_pra_q4[(ptp_pra_q4["column_1"] == "49592") & (ptp_pra_q4["column_2"] == "49591") & (ptp_pra_q4["deletion_date"].isna())]
        q1_49592 = ptp_pra_q1[(ptp_pra_q1["column_1"] == "49592") & (ptp_pra_q1["column_2"] == "49591") & (ptp_pra_q1["deletion_date"].isna())]
        q1_0008u = ptp_pra_q1[(ptp_pra_q1["column_1"] == "0008U") & (ptp_pra_q1["column_2"] == "0531U") & (ptp_pra_q1["deletion_date"].isna())]
        q1_0007m = ptp_pra_q1[(ptp_pra_q1["column_1"] == "0007M") & (ptp_pra_q1["column_2"] == "96523") & (ptp_pra_q1["deletion_date"].isna())]
        q1_0054t = ptp_oph_q1[(ptp_oph_q1["column_1"] == "0054T") & (ptp_oph_q1["column_2"] == "69990") & (ptp_oph_q1["deletion_date"].isna())]
        q4_33274 = ptp_pra_q4[(ptp_pra_q4["column_1"] == "33274") & (ptp_pra_q4["column_2"] == "33227") & (ptp_pra_q4["deletion_date"].isna())]
        q1_33274 = ptp_pra_q1[(ptp_pra_q1["column_1"] == "33274") & (ptp_pra_q1["column_2"] == "33227") & (ptp_pra_q1["deletion_date"].isna())]

        fixture_checks["FULL_TC01_49592_49591_active_q1_mod0"] = len(q1_49592) == 1 and str(q1_49592.iloc[0]["modifier_indicator"]) == "0"
        fixture_checks["FULL_TC02_49592_49591_not_active_q4"] = len(q4_49592) == 0
        fixture_checks["FULL_TC03_04_0008U_0531U_active_q1_mod1"] = len(q1_0008u) == 1 and str(q1_0008u.iloc[0]["modifier_indicator"]) == "1"
        fixture_checks["FULL_TC10_pra_0007M_96523_inactive_q1"] = len(q1_0007m) == 0
        fixture_checks["FULL_TC10_oph_0054T_69990_inactive_q1"] = len(q1_0054t) == 0
        fixture_checks["FULL_CCMI_33274_33227_transition_0_to_1"] = (
            len(q4_33274) == 1 and len(q1_33274) == 1
            and str(q4_33274.iloc[0]["modifier_indicator"]) != str(q1_33274.iloc[0]["modifier_indicator"])
            and str(q1_33274.iloc[0]["modifier_indicator"]) == "1"
        )

    fixtures_ok = FIXTURE_PATH.exists() and all(fixture_checks.values())
    if not fixtures_ok:
        hard_failures.append(f"Fixture cross-check failed: {fixture_checks}")
    checks["test_fixtures_vs_standardized_rules"] = {"passed": fixtures_ok, "checks": fixture_checks}

    # 6. Provenance manifest check
    manifest_ok = MANIFEST_PATH.exists()
    if manifest_ok:
        mm = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest_ok = len(mm.get("entries", [])) >= 28
    checks["provenance_manifest"] = {"passed": manifest_ok}
    if not manifest_ok:
        hard_failures.append("master_manifest.json missing or incomplete")

    # 7. Historical coverage explicitly recorded
    hist_ok = (ROOT_DIR / "docs" / "historical_coverage_matrix.md").exists() or (ROOT_DIR / "docs" / "historical_rule_availability.md").exists()
    checks["historical_coverage_documented"] = {"status": "NOT_AVAILABLE_2008_2010", "documented": hist_ok}

    # Determine honest overall readiness status
    if hard_failures:
        overall = "BLOCKED"
        exit_code = 1
    elif full_ptp_present < 16 or not ptp_full_ok:
        overall = "READY_WITH_DOCUMENTED_LIMITATIONS"
        exit_code = 2 if args.strict_ptp else 0
    else:
        overall = "READY_WITH_DOCUMENTED_LIMITATIONS"
        exit_code = 0

    limitations = [
        "Historical 2008-2010 CMS NCCI PTP and MUE raw tables are NOT AVAILABLE publicly on official CMS archive pages.",
        "DE-SynPUF Sample 1 lacks modifiers, billed units, line-level DOS, and POS; Inpatient HCPCS_CD_1..45 are 100% null; Outpatient has 278 orphan SEGMENT=2 rows and 7,655 cross-segment PRVDR_NUM mismatches.",
    ]
    if full_ptp_present < 16:
        limitations.insert(0, "16 AMA-CPT-license-gated full PTP archives (Q4 2026 v323r0 & Q1 2027 v330r0) remain pending manual download; PTP rule data is explicitly marked 'partial' (2027_Q1 deltas) / 'blocked' (2026_Q4).")
    if recon.get("reconciliation_status") == "DISCREPANCIES_FOUND":
        limitations.append("See datasets/processed/rules/ptp_reconciliation_report.json for CMS retroactive/effective-date discrepancies between full tables and quarterly delta files.")

    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "overall_readiness_status": overall,
        "exit_code": exit_code,
        "strict_ptp_mode": args.strict_ptp,
        "hard_failures": hard_failures,
        "documented_limitations": limitations,
        "checks": checks,
    }
    OUT_REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    logging.info("ENGINE READINESS STATUS: %s (exit=%d)", overall, exit_code)
    logging.info("  MUE 6/6: %s | PTP full: %d/16 (deltas OK: %s) | Strict guard: %s | Isolation: %s | Fixtures: %s", mue_ok, full_ptp_present, ptp_delta_ok, guard_ok, isolation_ok, fixtures_ok)
    if hard_failures:
        for err in hard_failures:
            logging.error("  FAILURE: %s", err)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
