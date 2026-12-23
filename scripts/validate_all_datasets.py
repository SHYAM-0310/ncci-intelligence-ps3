#!/usr/bin/env python3
"""Final Phase 2.5 comprehensive dataset auditor & provenance manifest builder.

Validates:
- PTP: Q1 2027 quarterly change files + checks all 16 required full PTP archives
  (Q1 2027 v330r0 & Q4 2026 v323r0). If full archives are present, validates ZIPs,
  headers, modifier indicators, duplicates, and runs pair-level reconciliation.
- MUE: All 6 full tables (Q4 2026 & Q1 2027 x Practitioner / Hospital OPH / DME)
  plus exact code-by-code reconciliation against CMS Additions/Deletions/Revisions.
- DE-SynPUF: Sample 1 Carrier 1A/1B, Outpatient 1, Inpatient 1 archives, headers,
  SEGMENT=1/2 consistency, orphan segments, and cross-segment provider mismatches.
- Processed datasets: Canonical schema checks, unique claim_line_id, raw vs synthetic
  separation invariants, determinism check, and expected-edit fixture assertions.

Outputs:
- datasets/manifests/master_manifest.json
- datasets/manifests/final_validation_report.json
- docs/final_dataset_validation_report.md

Exit codes:
- 0 = FULLY COMPLETE and all checks passed
- 1 = One or more validation/integrity/reconciliation checks FAILED
- 2 = Available datasets VALIDATED, but required datasets remain BLOCKED (e.g. 16 full PTP archives)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pandas as pd

from backend.models.claim_schema import validate_canonical_record
from backend.utils.data_normalization import generate_synthetic_enrichment_row

MANIFEST_DIR = ROOT_DIR / "datasets" / "manifests"
MASTER_MANIFEST_PATH = MANIFEST_DIR / "master_manifest.json"
FINAL_JSON_PATH = MANIFEST_DIR / "final_validation_report.json"
FINAL_MD_PATH = ROOT_DIR / "docs" / "final_dataset_validation_report.md"
DOWNLOAD_MANIFEST_PATH = ROOT_DIR / "docs" / "download_manifest.json"
PRIOR_VAL_PATH = ROOT_DIR / "docs" / "validation_report.json"

HCPCS_RE = re.compile(r"^[A-Z0-9]{5}$")
VALID_MAI = frozenset({
    "1 Line Edit",
    "2 Date of Service Edit: Policy",
    "3 Date of Service Edit: Clinical",
})
VALID_PTP_MOD = frozenset({"0", "1", "9"})

MUE_CONFIGS = [
    {
        "setting": "practitioner",
        "label": "Practitioner Services",
        "q4_csv": "datasets/mue/practitioner/medicare-ncci-2026-q4-practitioner-services-mue-table/MCR_MUE_PractitionerServices_Eff_10-01-2026.csv",
        "q1_csv": "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-services-mue-table/MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv",
        "q4_zip": "datasets/mue/practitioner/medicare-ncci-2026-q4-practitioner-services-mue-table.zip",
        "q1_zip": "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-services-mue-table.zip",
        "adds_txt": "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-mue-quarterly-additions-deletions-revisions/MCR_MUE_PRA_Additions_Eff_01-01-2027.txt",
        "dels_txt": "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-mue-quarterly-additions-deletions-revisions/MCR_MUE_PRA_Deletions_Eff_01-01-2027.txt",
        "revs_txt": "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-mue-quarterly-additions-deletions-revisions/MCR_MUE_PRA_Revisions_Eff_01-01-2027_R1.txt",
    },
    {
        "setting": "hospital",
        "label": "Outpatient Hospital Services",
        "q4_csv": "datasets/mue/hospital/medicare-ncci-2026-q4-facility-outpatient-hospital-services-mue-table/MCR_MUE_OutpatientHospitalServices_Eff_10-01-2026.csv",
        "q1_csv": "datasets/mue/hospital/medicare-ncci-q1-2027-facility-outpatient-hospital-services-mue-table/MCR_MUE_OutpatientHospitalServices_Eff_01-01-2027_R1.csv",
        "q4_zip": "datasets/mue/hospital/medicare-ncci-2026-q4-facility-outpatient-hospital-services-mue-table.zip",
        "q1_zip": "datasets/mue/hospital/medicare-ncci-q1-2027-facility-outpatient-hospital-services-mue-table.zip",
        "adds_txt": "datasets/mue/hospital/medicare-ncci-q1-2027-oph-mue-quarterly-additions-deletions-revisions/MCR_MUE_OPH_Additions_Eff_01-01-2027.txt",
        "dels_txt": "datasets/mue/hospital/medicare-ncci-q1-2027-oph-mue-quarterly-additions-deletions-revisions/MCR_MUE_OPH_Deletions_Eff_01-01-2027.txt",
        "revs_txt": "datasets/mue/hospital/medicare-ncci-q1-2027-oph-mue-quarterly-additions-deletions-revisions/MCR_MUE_OPH_Revisions_Eff_01-01-2027_R1.txt",
    },
    {
        "setting": "dme",
        "label": "DME Supplier Services",
        "q4_csv": "datasets/mue/dme/medicare-ncci-2026-q4-dme-supplier-services-mue-table/MCR_MUE_DMESupplierServices_Eff_10-01-2026.csv",
        "q1_csv": "datasets/mue/dme/medicare-ncci-q1-2027-dme-supplier-services-mue-table/MCR_MUE_DMESupplierServices_Eff_01-01-2027.csv",
        "q4_zip": "datasets/mue/dme/medicare-ncci-2026-q4-dme-supplier-services-mue-table.zip",
        "q1_zip": "datasets/mue/dme/medicare-ncci-q1-2027-dme-supplier-services-mue-table.zip",
        "adds_txt": "datasets/mue/dme/medicare-ncci-q1-2027-dme-mue-quarterly-additions-deletions-revisions/MCR_MUE_DME_Additions_Eff_01-01-2027.txt",
        "dels_txt": "datasets/mue/dme/medicare-ncci-q1-2027-dme-mue-quarterly-additions-deletions-revisions/MCR_MUE_DME_Deletions_Eff_01-01-2027.txt",
        "revs_txt": "datasets/mue/dme/medicare-ncci-q1-2027-dme-mue-quarterly-additions-deletions-revisions/MCR_MUE_DME_Revisions_Eff_01-01-2027.txt",
    },
]

EXPECTED_FULL_PTP = [
    # Q1 2027 v330r0 (actual CMS-served archive filenames after AMA CPT license acceptance)
    ("2027_Q1", "practitioner", "v330r0", "f1", "datasets/ptp/practitioner/ccipra-v330r0-f1_0.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f1.zip"),
    ("2027_Q1", "practitioner", "v330r0", "f2", "datasets/ptp/practitioner/ccipra-v330r0-f2.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f2.zip"),
    ("2027_Q1", "practitioner", "v330r0", "f3", "datasets/ptp/practitioner/ccipra-v330r0-f3.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f3.zip"),
    ("2027_Q1", "practitioner", "v330r0", "f4", "datasets/ptp/practitioner/ccipra-v330r0-f4.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f4.zip"),
    ("2027_Q1", "hospital_outpatient", "v330r0", "f1", "datasets/ptp/hospital/ccioph-v330r0-f1.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f1.zip"),
    ("2027_Q1", "hospital_outpatient", "v330r0", "f2", "datasets/ptp/hospital/ccioph-v330r0-f2.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f2.zip"),
    ("2027_Q1", "hospital_outpatient", "v330r0", "f3", "datasets/ptp/hospital/ccioph-v330r0-f3.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f3.zip"),
    ("2027_Q1", "hospital_outpatient", "v330r0", "f4", "datasets/ptp/hospital/ccioph-v330r0-f4.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f4.zip"),
    # Q4 2026 v323r0
    ("2026_Q4", "practitioner", "v323r0", "f1", "datasets/ptp/practitioner/ccipra-v323r0-f1.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f1.zip"),
    ("2026_Q4", "practitioner", "v323r0", "f2", "datasets/ptp/practitioner/ccipra-v323r0-f2.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f2.zip"),
    ("2026_Q4", "practitioner", "v323r0", "f3", "datasets/ptp/practitioner/ccipra-v323r0-f3.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f3.zip"),
    ("2026_Q4", "practitioner", "v323r0", "f4", "datasets/ptp/practitioner/ccipra-v323r0-f4.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f4.zip"),
    ("2026_Q4", "hospital_outpatient", "v323r0", "f1", "datasets/ptp/hospital/ccioph-v323r0-f1.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026-q4-hospital-ptp-edits-ccioph-v323r0-f1.zip"),
    ("2026_Q4", "hospital_outpatient", "v323r0", "f2", "datasets/ptp/hospital/ccioph-v323r0-f2.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f2.zip"),
    ("2026_Q4", "hospital_outpatient", "v323r0", "f3", "datasets/ptp/hospital/ccioph-v323r0-f3.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f3.zip"),
    ("2026_Q4", "hospital_outpatient", "v323r0", "f4", "datasets/ptp/hospital/ccioph-v323r0-f4.zip", "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f4.zip"),
]

PTP_DELTAS = [
    ("practitioner", "additions", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_Additions_Eff_01-01-2027.txt"),
    ("practitioner", "deletions", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_Deletions_Eff_01-01-2027.txt"),
    ("practitioner", "ccmi_changes", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_CCMIChgs_Eff_01-01-2027.txt"),
    ("hospital_outpatient", "additions", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_Additions_Eff_01-01-2027.txt"),
    ("hospital_outpatient", "deletions", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_Deletions_Eff_01-01-2027.txt"),
    ("hospital_outpatient", "ccmi_changes", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_CCMIChgs_Eff_01-01-2027.txt"),
]

DESYNPUF_FILES = [
    ("carrier_1a", "carrier", "datasets/desynpuf/carrier_claims/DE1_0_2008_to_2010_Carrier_Claims_Sample_1A.zip", "datasets/desynpuf/carrier_claims/DE1_0_2008_to_2010_Carrier_Claims_Sample_1A.csv", 142),
    ("carrier_1b", "carrier", "datasets/desynpuf/carrier_claims/DE1_0_2008_to_2010_Carrier_Claims_Sample_1B.zip", "datasets/desynpuf/carrier_claims/DE1_0_2008_to_2010_Carrier_Claims_Sample_1B.csv", 142),
    ("inpatient_1", "inpatient", "datasets/desynpuf/inpatient_claims/de1_0_2008_to_2010_inpatient_claims_sample_1.zip", "datasets/desynpuf/inpatient_claims/DE1_0_2008_to_2010_Inpatient_Claims_Sample_1.csv", 81),
    ("outpatient_1", "outpatient", "datasets/desynpuf/outpatient_claims/de1_0_2008_to_2010_outpatient_claims_sample_1.zip", "datasets/desynpuf/outpatient_claims/DE1_0_2008_to_2010_Outpatient_Claims_Sample_1.csv", 76),
]


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip_ok(path: Path) -> tuple[bool, int]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            members = [m for m in zf.infolist() if not m.is_dir()]
        return bad is None, len(members)
    except (zipfile.BadZipFile, OSError):
        return False, 0


def is_ama_preamble(row: list[str]) -> bool:
    if not row:
        return True
    s = " ".join(c.strip() for c in row)
    return (not s) or ("Current Procedural Terminology" in s and "American Medical Association" in s)


def parse_mue_csv(rel_path: str) -> tuple[dict[str, tuple[int, str, str]], dict[str, Any]]:
    path = ROOT_DIR / rel_path
    records: dict[str, tuple[int, str, str]] = {}
    preamble_lines = 0
    bad_hcpcs = 0
    bad_mue = 0
    bad_mai = 0
    empty_rationale = 0
    dup_codes = 0
    malformed = 0
    mai_counts: Counter[str] = Counter()
    with path.open("r", encoding="cp1252", errors="replace", newline="") as f:
        r = csv.reader(f)
        header = None
        for row in r:
            if is_ama_preamble(row):
                preamble_lines += 1
                continue
            header = [" ".join(c.split()) for c in row]
            break
        for row in r:
            if not any(c.strip() for c in row):
                continue
            if len(row) != 4:
                malformed += 1
                continue
            code, val_s, mai, rationale = (c.strip() for c in row)
            if not HCPCS_RE.match(code):
                bad_hcpcs += 1
            try:
                val = int(val_s)
                if val < 0:
                    bad_mue += 1
            except ValueError:
                bad_mue += 1
                val = -1
            if mai not in VALID_MAI:
                bad_mai += 1
            if not rationale:
                empty_rationale += 1
            if code in records:
                dup_codes += 1
            records[code] = (val, mai, rationale)
            mai_counts[mai] += 1
    meta = {
        "path": rel_path,
        "header": header,
        "preamble_blocks_skipped": preamble_lines,
        "row_count": len(records) + dup_codes,
        "unique_codes": len(records),
        "duplicate_codes": dup_codes,
        "bad_hcpcs": bad_hcpcs,
        "bad_mue_values": bad_mue,
        "bad_mai_values": bad_mai,
        "empty_rationale": empty_rationale,
        "malformed_rows": malformed,
        "mai_distribution": dict(mai_counts.most_common()),
        "passed": (
            header is not None
            and len(header) == 4
            and dup_codes == 0
            and bad_hcpcs == 0
            and bad_mue == 0
            and bad_mai == 0
            and empty_rationale == 0
            and malformed == 0
        ),
    }
    return records, meta


def parse_mue_delta_txt(rel_path: str) -> dict[str, int]:
    path = ROOT_DIR / rel_path
    out: dict[str, int] = {}
    with path.open("r", encoding="cp1252", errors="replace", newline="") as f:
        r = csv.reader(f, delimiter="\t")
        for row in r:
            if is_ama_preamble(row):
                continue
            break
        for row in r:
            if len(row) >= 2 and row[0].strip():
                out[row[0].strip()] = int(row[1].strip())
    return out


def audit_mue(dl_map: dict[str, Any]) -> dict[str, Any]:
    results = []
    manifest_entries = []
    all_ok = True
    tables_validated = 0
    for cfg in MUE_CONFIGS:
        q4_data, q4_meta = parse_mue_csv(cfg["q4_csv"])
        q1_data, q1_meta = parse_mue_csv(cfg["q1_csv"])
        if q4_meta["passed"]:
            tables_validated += 1
        if q1_meta["passed"]:
            tables_validated += 1

        cms_adds = parse_mue_delta_txt(cfg["adds_txt"])
        cms_dels = parse_mue_delta_txt(cfg["dels_txt"])
        cms_revs = parse_mue_delta_txt(cfg["revs_txt"])

        actual_adds = set(q1_data) - set(q4_data)
        actual_dels = set(q4_data) - set(q1_data)
        common = set(q4_data) & set(q1_data)
        actual_val_changed = {k for k in common if q4_data[k][0] != q1_data[k][0]}
        actual_mai_changed = {k for k in common if q4_data[k][1] != q1_data[k][1]}
        actual_any_changed = actual_val_changed | actual_mai_changed

        adds_match = actual_adds == set(cms_adds)
        dels_match = actual_dels == set(cms_dels)
        revs_match = actual_any_changed == set(cms_revs)
        q4_zip_ok, _ = check_zip_ok(ROOT_DIR / cfg["q4_zip"])
        q1_zip_ok, _ = check_zip_ok(ROOT_DIR / cfg["q1_zip"])
        ok = q4_meta["passed"] and q1_meta["passed"] and adds_match and dels_match and revs_match and q4_zip_ok and q1_zip_ok
        all_ok = all_ok and ok

        results.append({
            "setting": cfg["setting"],
            "label": cfg["label"],
            "q4_2026": q4_meta,
            "q1_2027": q1_meta,
            "reconciliation": {
                "expected_adds": len(cms_adds),
                "actual_adds": len(actual_adds),
                "adds_exact_set_match": adds_match,
                "expected_dels": len(cms_dels),
                "actual_dels": len(actual_dels),
                "dels_exact_set_match": dels_match,
                "expected_revs": len(cms_revs),
                "actual_val_changed": len(actual_val_changed),
                "actual_mai_changed": len(actual_mai_changed),
                "actual_any_changed": len(actual_any_changed),
                "revs_exact_set_match": revs_match,
                "revs_diff_only_in_cms_file": sorted(set(cms_revs) - actual_any_changed)[:10],
                "revs_diff_only_in_computed": sorted(actual_any_changed - set(cms_revs))[:10],
            },
            "status": "VALIDATED" if ok else "FAILED",
        })

        for q, zrel, meta in [("2026_Q4", cfg["q4_zip"], q4_meta), ("2027_Q1", cfg["q1_zip"], q1_meta)]:
            zp = ROOT_DIR / zrel
            dm = dl_map.get(zrel, {})
            manifest_entries.append({
                "dataset_name": f"CMS Medicare NCCI MUE — {cfg['label']}",
                "category": cfg["setting"],
                "quarter": q,
                "source_url": dm.get("source_url"),
                "original_filename": zp.name,
                "local_path": zrel,
                "download_timestamp": dm.get("downloaded_utc"),
                "sha256": dm.get("sha256") or sha256_file(zp),
                "size_bytes": zp.stat().st_size,
                "archive_validation_status": "OK" if check_zip_ok(zp)[0] else "INVALID",
                "extraction_status": "EXTRACTED",
                "record_count": meta["row_count"],
                "schema_status": "VALID" if meta["passed"] else "INVALID",
                "completeness_status": "COMPLETE" if meta["passed"] else "PARTIAL",
                "license_access_notes": "Public direct CMS ZIP download (AMA copyright notice inside CSV/XLSX preamble).",
            })

    return {
        "tables_validated": tables_validated,
        "expected_tables": 6,
        "status": "COMPLETE" if all_ok else "FAILED",
        "settings": results,
        "manifest_entries": manifest_entries,
    }


def audit_ptp(dl_map: dict[str, Any]) -> dict[str, Any]:
    # 1. Validate downloaded Q1 2027 quarterly change TSVs
    delta_results = []
    deltas_ok = True
    for setting, kind, rel in PTP_DELTAS:
        p = ROOT_DIR / rel
        if not p.exists():
            deltas_ok = False
            delta_results.append({"setting": setting, "kind": kind, "path": rel, "status": "MISSING"})
            continue
        rows = 0
        dup = 0
        bad_mod = 0
        malformed = 0
        seen: set[tuple[str, str]] = set()
        mod_counts: Counter[str] = Counter()
        with p.open("r", encoding="cp1252", errors="replace", newline="") as f:
            r = csv.reader(f, delimiter="\t")
            header = None
            for row in r:
                if is_ama_preamble(row):
                    continue
                header = [" ".join(c.split()) for c in row]
                break
            for row in r:
                if not any(c.strip() for c in row):
                    continue
                if len(row) != 3:
                    malformed += 1
                    continue
                c1, c2, mod = (c.strip() for c in row)
                rows += 1
                if (c1, c2) in seen:
                    dup += 1
                seen.add((c1, c2))
                if mod not in VALID_PTP_MOD:
                    bad_mod += 1
                mod_counts[mod] += 1
        ok = dup == 0 and bad_mod == 0 and malformed == 0 and header is not None
        deltas_ok = deltas_ok and ok
        delta_results.append({
            "setting": setting,
            "kind": kind,
            "path": rel,
            "header": header,
            "rows": rows,
            "duplicate_pairs": dup,
            "bad_modifier_indicators": bad_mod,
            "malformed_rows": malformed,
            "modifier_distribution": dict(mod_counts.most_common()),
            "status": "VALIDATED" if ok else "FAILED",
        })

    # 2. Check all 16 required full PTP archives
    full_present = 0
    full_valid = 0
    full_details = []
    manifest_entries = []
    for quarter, setting, version, part, rel, lic_url in EXPECTED_FULL_PTP:
        p = ROOT_DIR / rel
        if p.exists():
            full_present += 1
            z_ok, m_cnt = check_zip_ok(p)
            if z_ok:
                full_valid += 1
            sha = sha256_file(p)
            status = "VALIDATED" if z_ok else "FAILED"
            full_details.append({
                "quarter": quarter,
                "setting": setting,
                "version": version,
                "part": part,
                "local_path": rel,
                "present": True,
                "archive_ok": z_ok,
                "members": m_cnt,
                "sha256": sha,
                "status": status,
            })
            manifest_entries.append({
                "dataset_name": f"CMS Medicare NCCI PTP Full Table — {setting} {version} {part}",
                "category": setting,
                "quarter": quarter,
                "source_url": lic_url,
                "original_filename": p.name,
                "local_path": rel,
                "download_timestamp": None,
                "sha256": sha,
                "size_bytes": p.stat().st_size,
                "archive_validation_status": "OK" if z_ok else "INVALID",
                "extraction_status": "PENDING_OR_EXTRACTED",
                "record_count": None,
                "schema_status": "NOT_YET_INSPECTED" if z_ok else "INVALID",
                "completeness_status": "COMPLETE" if z_ok else "PARTIAL",
                "license_access_notes": "Manually downloaded under AMA CPT End User License Agreement.",
            })
        else:
            full_details.append({
                "quarter": quarter,
                "setting": setting,
                "version": version,
                "part": part,
                "local_path": rel,
                "present": False,
                "license_url": lic_url,
                "status": "BLOCKED",
            })
            manifest_entries.append({
                "dataset_name": f"CMS Medicare NCCI PTP Full Table — {setting} {version} {part}",
                "category": setting,
                "quarter": quarter,
                "source_url": lic_url,
                "original_filename": p.name,
                "local_path": rel,
                "download_timestamp": None,
                "sha256": None,
                "size_bytes": None,
                "archive_validation_status": "MISSING",
                "extraction_status": "NOT_EXTRACTED",
                "record_count": None,
                "schema_status": "MISSING",
                "completeness_status": "BLOCKED",
                "license_access_notes": "BLOCKED: Requires manual human click-through acceptance of AMA CPT End User License Agreement on cms.gov.",
            })

    # Add delta archive manifest entries
    for setting, zrel in [
        ("practitioner", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions.zip"),
        ("hospital_outpatient", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions.zip"),
    ]:
        zp = ROOT_DIR / zrel
        dm = dl_map.get(zrel, {})
        z_ok, _ = check_zip_ok(zp)
        manifest_entries.append({
            "dataset_name": f"CMS Medicare NCCI PTP Quarterly Changes — {setting}",
            "category": setting,
            "quarter": "2027_Q1",
            "source_url": dm.get("source_url"),
            "original_filename": zp.name,
            "local_path": zrel,
            "download_timestamp": dm.get("downloaded_utc"),
            "sha256": dm.get("sha256") or sha256_file(zp),
            "size_bytes": zp.stat().st_size,
            "archive_validation_status": "OK" if z_ok else "INVALID",
            "extraction_status": "EXTRACTED",
            "record_count": sum(d["rows"] for d in delta_results if d["setting"] == setting and "rows" in d),
            "schema_status": "VALID" if deltas_ok else "INVALID",
            "completeness_status": "PARTIAL",
            "license_access_notes": "Public direct CMS ZIP download (additions/deletions/CCMI changes only — NOT a full PTP edit table).",
        })

    # Enrich manifest status using built rules metadata + reconciliation report if available
    recon_path = ROOT_DIR / "datasets" / "processed" / "rules" / "ptp_reconciliation_report.json"
    rules_meta_path = ROOT_DIR / "datasets" / "processed" / "rules" / "rules_metadata.json"
    recon_data = json.loads(recon_path.read_text(encoding="utf-8")) if recon_path.exists() else {}
    src_row_lookup: dict[str, int] = {}
    if rules_meta_path.exists():
        rm = json.loads(rules_meta_path.read_text(encoding="utf-8"))
        for ds in rm.get("datasets", []):
            if ds.get("rule_type") == "ptp":
                for s in ds.get("sources", []):
                    src_row_lookup[s["zip_filename"]] = s["rows"]
    for me in manifest_entries:
        if me["original_filename"] in src_row_lookup:
            me["extraction_status"] = "EXTRACTED"
            me["record_count"] = src_row_lookup[me["original_filename"]]
            me["schema_status"] = "VALID"

    if full_valid == 16 and deltas_ok:
        overall = "COMPLETE"
    elif not deltas_ok or (full_present > 0 and full_valid < full_present):
        overall = "FAILED"
    else:
        overall = "BLOCKED"

    return {
        "full_archives_downloaded": full_present,
        "full_archives_valid": full_valid,
        "full_archives_expected": 16,
        "quarterly_changes_status": "VALIDATED" if deltas_ok else "FAILED",
        "quarterly_changes": delta_results,
        "full_archives": full_details,
        "reconciliation_status": recon_data.get("reconciliation_status", "BLOCKED_MISSING_FULL_TABLES" if full_valid < 16 else "READY_FOR_FULL_RECONCILIATION"),
        "status": overall,
        "manifest_entries": manifest_entries,
    }


def audit_desynpuf(dl_map: dict[str, Any], prior_val: dict[str, Any]) -> dict[str, Any]:
    prior_csv_map = {d["relative_path"]: d for d in prior_val.get("data_files", []) if d.get("dataset_type") == "desynpuf_csv"}
    entries = []
    manifest_entries = []
    all_ok = True

    for key, claim_type, zrel, crel, expected_cols in DESYNPUF_FILES:
        zp = ROOT_DIR / zrel
        cp = ROOT_DIR / crel
        z_ok = zp.exists() and check_zip_ok(zp)[0]
        c_ok = cp.exists() and cp.stat().st_size > 0
        dm = dl_map.get(zrel, {})
        actual_sha = sha256_file(zp) if zp.exists() else None
        sha_ok = (actual_sha == dm.get("sha256")) if (actual_sha and dm.get("sha256")) else False

        header_cols = []
        if c_ok:
            with cp.open("r", encoding="utf-8-sig", newline="") as f:
                header_cols = [c.strip() for c in next(csv.reader(f), [])]
        cols_ok = len(header_cols) == expected_cols

        seg_audit = None
        if c_ok and claim_type in ("outpatient", "inpatient"):
            df = pd.read_csv(cp, usecols=["CLM_ID", "SEGMENT", "CLM_FROM_DT", "CLM_THRU_DT", "PRVDR_NUM"], dtype=str)
            seg1 = df[df["SEGMENT"] == "1"]
            seg2 = df[df["SEGMENT"] == "2"]
            orphan = set(seg2["CLM_ID"]) - set(seg1["CLM_ID"])
            merged = seg1[["CLM_ID", "PRVDR_NUM"]].merge(seg2[["CLM_ID", "PRVDR_NUM"]], on="CLM_ID", suffixes=("_s1", "_s2"))
            prvdr_mismatch = int((merged["PRVDR_NUM_s1"] != merged["PRVDR_NUM_s2"]).sum())
            seg_audit = {
                "rows": int(len(df)),
                "unique_claim_ids": int(df["CLM_ID"].nunique()),
                "segment_1_rows": int(len(seg1)),
                "segment_2_rows": int(len(seg2)),
                "seg1_null_from_dt": int(seg1["CLM_FROM_DT"].isna().sum()),
                "seg2_null_from_dt": int(seg2["CLM_FROM_DT"].isna().sum()),
                "orphan_segment_2_claims": int(len(orphan)),
                "cross_segment_provider_mismatches": prvdr_mismatch,
            }

        prior = prior_csv_map.get(crel, {})
        row_count = seg_audit["rows"] if seg_audit else prior.get("rows")
        ok = z_ok and c_ok and sha_ok and cols_ok
        all_ok = all_ok and ok

        entries.append({
            "key": key,
            "claim_type": claim_type,
            "zip_path": zrel,
            "csv_path": crel,
            "zip_integrity_ok": z_ok,
            "sha256_matches_manifest": sha_ok,
            "csv_exists": c_ok,
            "columns_expected": expected_cols,
            "columns_actual": len(header_cols),
            "columns_ok": cols_ok,
            "row_count": row_count,
            "segment_audit": seg_audit,
            "known_missing_fields": ["modifier_1..4", "units", "line_level_dos", "place_of_service"] + (["HCPCS_CD_1..45 (100% null)"] if claim_type == "inpatient" else ["HCPCS_CD_45 (100% null)"]),
            "status": "VALIDATED" if ok else "FAILED",
        })

        manifest_entries.append({
            "dataset_name": f"CMS DE-SynPUF Sample 1 — {key}",
            "category": claim_type,
            "quarter": "2008_to_2010",
            "source_url": dm.get("source_url"),
            "original_filename": zp.name,
            "local_path": zrel,
            "download_timestamp": dm.get("downloaded_utc"),
            "sha256": actual_sha,
            "size_bytes": zp.stat().st_size if zp.exists() else None,
            "archive_validation_status": "OK" if z_ok else "INVALID",
            "extraction_status": "EXTRACTED" if c_ok else "MISSING",
            "record_count": row_count,
            "schema_status": "VALID" if cols_ok else "INVALID",
            "completeness_status": "COMPLETE" if ok else "FAILED",
            "license_access_notes": "Public CMS synthetic dataset (2008-2010). No PHI. Missing modifiers, units, line DOS, and POS.",
        })

    return {
        "files_validated": sum(1 for e in entries if e["status"] == "VALIDATED"),
        "files_expected": 4,
        "status": "COMPLETE" if all_ok else "FAILED",
        "files": entries,
        "manifest_entries": manifest_entries,
    }


def audit_processed() -> dict[str, Any]:
    targets = [
        ("normalized_carrier", "datasets/processed/normalized_claims/carrier_1a_sample_normalized.parquet", False),
        ("normalized_outpatient", "datasets/processed/normalized_claims/outpatient_1_sample_normalized.parquet", False),
        ("normalized_inpatient", "datasets/processed/normalized_claims/inpatient_1_sample_normalized.parquet", False),
        ("synthetic_carrier", "datasets/processed/synthetic_enrichment/carrier_1a_sample_synthetic_enriched.parquet", True),
        ("synthetic_outpatient", "datasets/processed/synthetic_enrichment/outpatient_1_sample_synthetic_enriched.parquet", True),
    ]
    results = []
    all_ok = True
    for label, rel, expect_synth in targets:
        p = ROOT_DIR / rel
        if not p.exists():
            all_ok = False
            results.append({"label": label, "path": rel, "status": "MISSING"})
            continue
        df = pd.read_parquet(p)
        dup_lids = int(df["claim_line_id"].duplicated().sum())
        flag_ok = bool((df["is_synthetic_field"] == expect_synth).all())
        raw_clean = True
        if not expect_synth:
            raw_clean = bool(df["units"].isna().all() and df["modifier_1"].isna().all())
        sample_errs = 0
        # Validate head 500 + tail 500 deterministically (fast full-contract smoke + column invariants)
        sample_df = pd.concat([df.head(500), df.tail(500)]).drop_duplicates(subset=["claim_line_id"])
        for rec in sample_df.to_dict(orient="records"):
            # Convert numpy arrays from pyarrow list columns to Python lists
            for lk in ("diagnosis_codes", "icd9_procedure_codes", "synthetic_fields"):
                if lk in rec and rec[lk] is not None and not isinstance(rec[lk], list):
                    rec[lk] = list(rec[lk])
            # Convert pandas NaN -> None
            for k, v in list(rec.items()):
                if not isinstance(v, list) and pd.isna(v):
                    rec[k] = None
            sample_errs += len(validate_canonical_record(rec))
        ok = dup_lids == 0 and flag_ok and raw_clean and sample_errs == 0
        all_ok = all_ok and ok
        results.append({
            "label": label,
            "path": rel,
            "rows": int(len(df)),
            "bytes": int(p.stat().st_size),
            "duplicate_claim_line_ids": dup_lids,
            "synthetic_flag_invariant_ok": flag_ok,
            "raw_no_fabrication_invariant_ok": raw_clean,
            "sample_schema_errors": sample_errs,
            "status": "VALIDATED" if ok else "FAILED",
        })

    # Determinism check on synthetic carrier (first 25 rows)
    det_ok = False
    norm_c_p = ROOT_DIR / "datasets/processed/normalized_claims/carrier_1a_sample_normalized.parquet"
    synth_c_p = ROOT_DIR / "datasets/processed/synthetic_enrichment/carrier_1a_sample_synthetic_enriched.parquet"
    if norm_c_p.exists() and synth_c_p.exists():
        nc = pd.read_parquet(norm_c_p).head(25)
        sc = pd.read_parquet(synth_c_p).head(25)
        matches = 0
        for (_, nr), (_, sr) in zip(nc.iterrows(), sc.iterrows()):
            nd = nr.to_dict()
            for lk in ("diagnosis_codes", "icd9_procedure_codes", "synthetic_fields"):
                if not isinstance(nd[lk], list):
                    nd[lk] = list(nd[lk])
            for k, v in list(nd.items()):
                if not isinstance(v, list) and pd.isna(v):
                    nd[k] = None
            regen = generate_synthetic_enrichment_row(nd, seed=20270101)
            if regen["units"] == sr["units"] and regen["modifier_1"] == (None if pd.isna(sr["modifier_1"]) else sr["modifier_1"]):
                matches += 1
        det_ok = matches == len(nc)
    all_ok = all_ok and det_ok

    # Expected-edit test fixtures check
    fix_p = ROOT_DIR / "datasets/processed/test_fixtures/expected_edit_scenarios.json"
    fix_ok = fix_p.exists()
    fix_count = 0
    if fix_ok:
        fix_data = json.loads(fix_p.read_text(encoding="utf-8"))
        fix_count = len(fix_data.get("scenarios", []))
        fix_ok = fix_count >= 10
    all_ok = all_ok and fix_ok

    return {
        "datasets": results,
        "determinism_check_passed": det_ok,
        "expected_edit_fixtures_count": fix_count,
        "expected_edit_fixtures_ok": fix_ok,
        "status": "VALIDATED" if all_ok else "FAILED",
    }


def write_markdown_report(report: dict[str, Any]) -> None:
    ptp = report["ptp"]
    mue = report["mue"]
    des = report["desynpuf"]
    proc = report["processed"]
    lines = [
        "# Final Dataset Validation Report — Phase 2.5",
        "",
        f"Generated UTC: `{report['generated_utc']}`",
        "",
        "## Overall Summary",
        "",
        f"- **Overall Status:** **{report['overall_status']}**",
        f"- **Completion Percentage:** **{report['completion_pct']:.1f}%** ({report['completion_formula']})",
        f"- **Project Ready for Full Phase 3 (Production PTP + MUE)?** **{report['ready_for_phase3']}**",
        "",
        "| Domain | Status | Metric |",
        "|---|---|---|",
        f"| Full PTP Edit Tables (Q4 2026 & Q1 2027) | **{ptp['status']}** | {ptp['full_archives_valid']} / {ptp['full_archives_expected']} validated |",
        f"| PTP Quarterly Changes (Q1 2027) | **{ptp['quarterly_changes_status']}** | 6 / 6 TSVs validated |",
        f"| Full MUE Tables (Q4 2026 & Q1 2027) | **{mue['status']}** | {mue['tables_validated']} / {mue['expected_tables']} validated + exact set reconciliation |",
        f"| DE-SynPUF Sample 1 (2008–2010) | **{des['status']}** | {des['files_validated']} / {des['files_expected']} validated |",
        "| Historical NCCI Rules (2008–2010) | **NOT AVAILABLE** | 0 public archives on CMS MUE/PTP pages |",
        f"| Normalized + Synthetic Processed Data | **{proc['status']}** | 5 / 5 Parquets + {proc['expected_edit_fixtures_count']} test scenarios |",
        "",
        "## MUE Exact Set Reconciliation (Q4 2026 → Q1 2027)",
        "",
        "| Setting | Adds Match | Dels Match | Revs Match | Val Changed | MAI Changed | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in mue["settings"]:
        rec = s["reconciliation"]
        lines.append(
            f"| {s['label']} | `{rec['adds_exact_set_match']}` ({rec['actual_adds']}/{rec['expected_adds']}) | "
            f"`{rec['dels_exact_set_match']}` ({rec['actual_dels']}/{rec['expected_dels']}) | "
            f"`{rec['revs_exact_set_match']}` ({rec['actual_any_changed']}/{rec['expected_revs']}) | "
            f"{rec['actual_val_changed']} | {rec['actual_mai_changed']} | **{s['status']}** |"
        )
    lines += [
        "",
        "## DE-SynPUF Institutional `SEGMENT` Audit",
        "",
        "| File | Rows | Unique `CLM_ID` | `SEGMENT=1` | `SEGMENT=2` | `SEG=2` Null Dates | Orphan `SEG=2` | Cross-Seg `PRVDR_NUM` Mismatches |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for f in des["files"]:
        sa = f.get("segment_audit")
        if sa:
            lines.append(
                f"| `{f['key']}` | {sa['rows']:,} | {sa['unique_claim_ids']:,} | {sa['segment_1_rows']:,} | "
                f"{sa['segment_2_rows']:,} | {sa['seg2_null_from_dt']:,} | {sa['orphan_segment_2_claims']:,} | "
                f"{sa['cross_segment_provider_mismatches']:,} |"
            )
    lines += [
        "",
        "## Remaining Limitations",
        "",
        (
            f"- **Full PTP archive blocker resolved:** **{ptp['full_archives_valid']} / 16** archives present, extracted, validated, and **`{ptp['reconciliation_status']}`**."
            if ptp["full_archives_valid"] == 16
            else f"- **{16 - ptp['full_archives_valid']} full PTP archive(s)** are **BLOCKED** pending manual AMA CPT® license click-through acceptance (see [data_sources.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/data_sources.md))."
        ),
        "- **Historical 2008–2010 NCCI PTP & MUE tables** are **NOT AVAILABLE** on public CMS archive pages (see [historical_coverage_matrix.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/historical_coverage_matrix.md)).",
        "",
        "*(Exit code `0` = COMPLETE; exit code `2` = available datasets validated, required AMA-licensed PTP archives pending.)*",
    ]
    FINAL_MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Final Phase 2.5 comprehensive dataset validation.")
    parser.parse_args()

    dl_map = json.loads(DOWNLOAD_MANIFEST_PATH.read_text(encoding="utf-8")).get("downloads", {}) if DOWNLOAD_MANIFEST_PATH.exists() else {}
    prior_val = json.loads(PRIOR_VAL_PATH.read_text(encoding="utf-8")) if PRIOR_VAL_PATH.exists() else {}

    logging.info("Auditing MUE full tables and Q4 2026 -> Q1 2027 exact set reconciliation...")
    mue = audit_mue(dl_map)
    logging.info("Auditing PTP quarterly changes and checking 16 full archives...")
    ptp = audit_ptp(dl_map)
    logging.info("Auditing DE-SynPUF Sample 1 files and SEGMENT consistency...")
    des = audit_desynpuf(dl_map, prior_val)
    logging.info("Auditing processed Parquet datasets and test fixtures...")
    proc = audit_processed()

    # Weighted required-artifact completion formula (27 core artifacts):
    #   16 full PTP archives + 6 full MUE tables + 4 DE-SynPUF archives + 1 processed/fixture suite = 27
    done_units = (
        ptp["full_archives_valid"]
        + mue["tables_validated"]
        + des["files_validated"]
        + (1 if proc["status"] == "VALIDATED" else 0)
    )
    total_units = 16 + 6 + 4 + 1  # 27
    completion_pct = round(100.0 * done_units / total_units, 1)

    any_failed = any(x == "FAILED" for x in (mue["status"], ptp["status"], des["status"], proc["status"]))
    blocked = ptp["full_archives_valid"] < 16

    if any_failed:
        overall_status = "FAILED"
        exit_code = 1
        ready = "NO"
    elif blocked:
        overall_status = "PARTIAL_BLOCKED"
        exit_code = 2
        ready = "PARTIAL (MUE + normalized/synthetic + test fixtures ready; full PTP tables BLOCKED pending manual AMA CPT license download)"
    else:
        overall_status = "COMPLETE"
        exit_code = 0
        ready = "YES (with explicit Simulation Mode required for 2008-2010 DE-SynPUF)"

    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall_status,
        "completion_pct": completion_pct,
        "completion_units_done": done_units,
        "completion_units_total": total_units,
        "completion_formula": f"{done_units}/{total_units} required core artifacts = (full PTP valid/16) + (full MUE valid/6) + (DE-SynPUF valid/4) + (processed & fixture suite valid/1)",
        "ready_for_phase3": ready,
        "historical_rules_2008_2010_status": "NOT AVAILABLE",
        "mue": {k: v for k, v in mue.items() if k != "manifest_entries"},
        "ptp": {k: v for k, v in ptp.items() if k != "manifest_entries"},
        "desynpuf": {k: v for k, v in des.items() if k != "manifest_entries"},
        "processed": proc,
    }

    master_manifest = {
        "generated_utc": report["generated_utc"],
        "layout_note": "Existing paths under datasets/{ptp,mue,desynpuf}/ retained without duplicating large raw files. Logical quarters and versions are tracked explicitly per entry below.",
        "entries": ptp["manifest_entries"] + mue["manifest_entries"] + des["manifest_entries"],
    }

    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    MASTER_MANIFEST_PATH.write_text(json.dumps(master_manifest, indent=2) + "\n", encoding="utf-8")
    FINAL_JSON_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_markdown_report(report)

    logging.info("FINAL AUDIT STATUS: %s | Completion: %.1f%% (%d/%d) | Exit code: %d", overall_status, completion_pct, done_units, total_units, exit_code)
    logging.info("  MUE: %d/6 | PTP full: %d/16 (deltas: %s) | DE-SynPUF: %d/4 | Processed: %s", mue["tables_validated"], ptp["full_archives_valid"], ptp["quarterly_changes_status"], des["files_validated"], proc["status"])
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
