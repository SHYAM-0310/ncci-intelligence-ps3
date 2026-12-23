#!/usr/bin/env python3
"""Build standardized, engine-ready rule datasets under datasets/processed/rules/.

Produces:
- datasets/processed/rules/mue/2026_Q4/{practitioner,hospital,dme}.parquet (completeness_status="complete")
- datasets/processed/rules/mue/2027_Q1/{practitioner,hospital,dme}.parquet (completeness_status="complete")
- datasets/processed/rules/ptp/2026_Q4/{practitioner,hospital}.parquet (completeness_status="complete" when all 4 parts present)
- datasets/processed/rules/ptp/2027_Q1/{practitioner,hospital}.parquet (completeness_status="complete" when all 4 parts present)
- datasets/processed/rules/ptp/2027_Q1/{practitioner,hospital}_quarterly_changes.parquet (audit delta files, NOT blindly appended!)
- datasets/processed/rules/ptp_reconciliation_report.json (TRUE pair-level Q4 2026 <-> Q1 2027 reconciliation)
- datasets/processed/rules/rules_metadata.json

Never modifies raw downloaded CMS files.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
RULES_DIR = ROOT_DIR / "datasets" / "processed" / "rules"

MUE_SOURCES = [
    ("2026_Q4", "2026-10-01", "2027-01-01", "practitioner", "datasets/mue/practitioner/medicare-ncci-2026-q4-practitioner-services-mue-table/MCR_MUE_PractitionerServices_Eff_10-01-2026.csv"),
    ("2026_Q4", "2026-10-01", "2027-01-01", "hospital", "datasets/mue/hospital/medicare-ncci-2026-q4-facility-outpatient-hospital-services-mue-table/MCR_MUE_OutpatientHospitalServices_Eff_10-01-2026.csv"),
    ("2026_Q4", "2026-10-01", "2027-01-01", "dme", "datasets/mue/dme/medicare-ncci-2026-q4-dme-supplier-services-mue-table/MCR_MUE_DMESupplierServices_Eff_10-01-2026.csv"),
    ("2027_Q1", "2027-01-01", "2027-04-01", "practitioner", "datasets/mue/practitioner/medicare-ncci-q1-2027-practitioner-services-mue-table/MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv"),
    ("2027_Q1", "2027-01-01", "2027-04-01", "hospital", "datasets/mue/hospital/medicare-ncci-q1-2027-facility-outpatient-hospital-services-mue-table/MCR_MUE_OutpatientHospitalServices_Eff_01-01-2027_R1.csv"),
    ("2027_Q1", "2027-01-01", "2027-04-01", "dme", "datasets/mue/dme/medicare-ncci-q1-2027-dme-supplier-services-mue-table/MCR_MUE_DMESupplierServices_Eff_01-01-2027.csv"),
]

PTP_DELTA_SOURCES = [
    ("2027_Q1", "2027-01-01", "practitioner", "addition", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_Additions_Eff_01-01-2027.txt"),
    ("2027_Q1", "2027-01-01", "practitioner", "deletion", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_Deletions_Eff_01-01-2027.txt"),
    ("2027_Q1", "2027-01-01", "practitioner", "ccmi_change", "datasets/ptp/practitioner/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_CCMIChgs_Eff_01-01-2027.txt"),
    ("2027_Q1", "2027-01-01", "hospital", "addition", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_Additions_Eff_01-01-2027.txt"),
    ("2027_Q1", "2027-01-01", "hospital", "deletion", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_Deletions_Eff_01-01-2027.txt"),
    ("2027_Q1", "2027-01-01", "hospital", "ccmi_change", "datasets/ptp/hospital/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions/MCR_NCCI_OCE_CCMIChgs_Eff_01-01-2027.txt"),
]

# Actual CMS-served filenames (after manual AMA CPT license acceptance)
FULL_PTP_EXPECTED = {
    ("2026_Q4", "practitioner"): ("v323r0", "2026-10-01", "2027-01-01", [
        "datasets/ptp/practitioner/ccipra-v323r0-f1.zip",
        "datasets/ptp/practitioner/ccipra-v323r0-f2.zip",
        "datasets/ptp/practitioner/ccipra-v323r0-f3.zip",
        "datasets/ptp/practitioner/ccipra-v323r0-f4.zip",
    ]),
    ("2026_Q4", "hospital"): ("v323r0", "2026-10-01", "2027-01-01", [
        "datasets/ptp/hospital/ccioph-v323r0-f1.zip",
        "datasets/ptp/hospital/ccioph-v323r0-f2.zip",
        "datasets/ptp/hospital/ccioph-v323r0-f3.zip",
        "datasets/ptp/hospital/ccioph-v323r0-f4.zip",
    ]),
    ("2027_Q1", "practitioner"): ("v330r0", "2027-01-01", "2027-04-01", [
        "datasets/ptp/practitioner/ccipra-v330r0-f1_0.zip",
        "datasets/ptp/practitioner/ccipra-v330r0-f2.zip",
        "datasets/ptp/practitioner/ccipra-v330r0-f3.zip",
        "datasets/ptp/practitioner/ccipra-v330r0-f4.zip",
    ]),
    ("2027_Q1", "hospital"): ("v330r0", "2027-01-01", "2027-04-01", [
        "datasets/ptp/hospital/ccioph-v330r0-f1.zip",
        "datasets/ptp/hospital/ccioph-v330r0-f2.zip",
        "datasets/ptp/hospital/ccioph-v330r0-f3.zip",
        "datasets/ptp/hospital/ccioph-v330r0-f4.zip",
    ]),
}


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_ama_preamble(row: list[str]) -> bool:
    if not row:
        return True
    s = " ".join(c.strip() for c in row)
    return (not s) or ("Current Procedural Terminology" in s and "American Medical Association" in s)


def _fmt_date(val: str) -> str | None:
    s = val.strip()
    if not s or s == "*":
        return None
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s


def build_mue_parquets() -> list[dict[str, Any]]:
    catalog: list[dict[str, Any]] = []
    for quarter, eff_dt, end_dt, category, rel in MUE_SOURCES:
        src = ROOT_DIR / rel
        src_sha = sha256_file(src)
        rows = []
        with src.open("r", encoding="cp1252", errors="replace", newline="") as f:
            r = csv.reader(f)
            for row in r:
                if is_ama_preamble(row):
                    continue
                break
            for row in r:
                if not any(c.strip() for c in row):
                    continue
                code, val_s, mai_label, rationale = (c.strip() for c in row)
                rows.append({
                    "procedure_code": code.upper(),
                    "mue_value": int(val_s),
                    "mai_code": int(mai_label[0]),
                    "mai_label": mai_label,
                    "rationale": rationale,
                    "category": category,
                    "quarter": quarter,
                    "effective_date": eff_dt,
                    "quarter_end_exclusive": end_dt,
                    "source_filename": src.name,
                    "source_sha256": src_sha,
                    "completeness_status": "complete",
                    "rule_provenance": "cms_official_public",
                })
        df = pd.DataFrame(rows)
        df["mue_value"] = df["mue_value"].astype("int32")
        df["mai_code"] = df["mai_code"].astype("int8")

        out_dir = RULES_DIR / "mue" / quarter
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{category}.parquet"
        df.to_parquet(out_path, index=False)
        logging.info("Wrote MUE %s/%s: %d rows -> %s", quarter, category, len(df), out_path.relative_to(ROOT_DIR))

        catalog.append({
            "rule_type": "mue",
            "quarter": quarter,
            "category": category,
            "effective_date": eff_dt,
            "quarter_end_exclusive": end_dt,
            "completeness_status": "complete",
            "rows": int(len(df)),
            "parquet_path": out_path.relative_to(ROOT_DIR).as_posix(),
            "parquet_bytes": out_path.stat().st_size,
            "parquet_sha256": sha256_file(out_path),
            "source_filename": src.name,
            "source_sha256": src_sha,
        })
    return catalog


def _find_extracted_txt(zip_rel: str) -> Path | None:
    zp = ROOT_DIR / zip_rel
    extract_dir = zp.parent / zp.stem
    if not extract_dir.exists():
        return None
    for p in sorted(extract_dir.iterdir()):
        if p.is_file() and p.suffix.lower() == ".txt":
            return p
    return None


def _load_full_ptp_group(quarter: str, category: str, version: str, q_start: str, q_end: str, zip_rels: list[str]) -> tuple[pd.DataFrame | None, dict[str, Any]]:
    frames: list[pd.DataFrame] = []
    sources_meta: list[dict[str, Any]] = []
    total_malformed = 0
    for zrel in zip_rels:
        zp = ROOT_DIR / zrel
        if not zp.exists():
            return None, {"status": "missing_zip", "missing": zrel}
        txt_path = _find_extracted_txt(zrel)
        if txt_path is None:
            return None, {"status": "missing_extracted_txt", "zip": zrel}

        z_sha = sha256_file(zp)
        t_sha = sha256_file(txt_path)
        df = pd.read_csv(
            txt_path,
            sep="\t",
            skiprows=6,
            header=None,
            names=[
                "column_1",
                "column_2",
                "in_existence_prior_1996",
                "effective_date_raw",
                "deletion_date_raw",
                "modifier_indicator",
                "ptp_edit_rationale",
            ],
            dtype=str,
            encoding="cp1252",
            keep_default_na=False,
            on_bad_lines="warn",
        )
        # Drop any trailing blank lines
        df = df[df["column_1"].str.strip() != ""].copy()
        malformed = int((df["column_2"].str.strip() == "").sum() + (~df["modifier_indicator"].str.strip().isin(["0", "1", "9"])).sum())
        total_malformed += malformed

        df["column_1"] = df["column_1"].str.strip().str.upper()
        df["column_2"] = df["column_2"].str.strip().str.upper()
        df["in_existence_prior_1996"] = df["in_existence_prior_1996"].str.strip() == "*"
        eff_s = df["effective_date_raw"].str.strip()
        df["effective_date"] = eff_s.where(~eff_s.str.match(r"^\d{8}$"), eff_s.str.slice(0, 4) + "-" + eff_s.str.slice(4, 6) + "-" + eff_s.str.slice(6, 8))
        df["effective_date"] = df["effective_date"].replace({"": None, "*": None})
        del_s = df["deletion_date_raw"].str.strip()
        df["deletion_date"] = del_s.where(~del_s.str.match(r"^\d{8}$"), del_s.str.slice(0, 4) + "-" + del_s.str.slice(4, 6) + "-" + del_s.str.slice(6, 8))
        df["deletion_date"] = df["deletion_date"].replace({"": None, "*": None})
        df["modifier_indicator"] = df["modifier_indicator"].str.strip()
        df["ptp_edit_rationale"] = df["ptp_edit_rationale"].str.strip()
        df["category"] = category
        df["quarter"] = quarter
        df["version"] = version
        df["quarter_start_inclusive"] = q_start
        df["quarter_end_exclusive"] = q_end
        df["source_filename"] = txt_path.name
        df["source_zip"] = zp.name
        df["source_sha256"] = t_sha
        df["completeness_status"] = "complete"
        df["rule_provenance"] = "cms_official_ama_licensed"

        keep_cols = [
            "column_1", "column_2", "in_existence_prior_1996", "effective_date", "deletion_date",
            "modifier_indicator", "ptp_edit_rationale", "category", "quarter", "version",
            "quarter_start_inclusive", "quarter_end_exclusive", "source_filename", "source_zip",
            "source_sha256", "completeness_status", "rule_provenance",
        ]
        frames.append(df[keep_cols])
        sources_meta.append({
            "zip_filename": zp.name,
            "zip_sha256": z_sha,
            "txt_filename": txt_path.name,
            "txt_sha256": t_sha,
            "rows": int(len(df)),
            "malformed_rows": malformed,
        })

    full_df = pd.concat(frames, ignore_index=True)
    # Use categorical dtype for compact Parquet size where helpful while preserving exact string values
    return full_df, {"sources": sources_meta, "total_rows": int(len(full_df)), "total_malformed": total_malformed}


def _reconcile_ptp_pair(q4_df: pd.DataFrame, q1_df: pd.DataFrame, delta_df: pd.DataFrame, category: str) -> dict[str, Any]:
    """Compare Q4 2026 full vs Q1 2027 full PTP tables against official CMS Q1 2027 deltas."""
    # Active-pair keys (latest row per pair? Keep full key sets of rows active on boundary dates)
    q4_pairs_all = set(zip(q4_df["column_1"], q4_df["column_2"]))
    q1_pairs_all = set(zip(q1_df["column_1"], q1_df["column_2"]))

    # Official CMS delta sets
    cms_adds = set(zip(delta_df[delta_df["change_type"] == "addition"]["column_1"], delta_df[delta_df["change_type"] == "addition"]["column_2"]))
    cms_dels = set(zip(delta_df[delta_df["change_type"] == "deletion"]["column_1"], delta_df[delta_df["change_type"] == "deletion"]["column_2"]))
    cms_ccmi_df = delta_df[delta_df["change_type"] == "ccmi_change"]
    cms_ccmi = {(r["column_1"], r["column_2"]): r["modifier_indicator"] for _, r in cms_ccmi_df.iterrows()}

    # Q1 rows with effective_date == 2027-01-01
    q1_eff_jan1 = q1_df[q1_df["effective_date"] == "2027-01-01"]
    q1_eff_jan1_pairs = set(zip(q1_eff_jan1["column_1"], q1_eff_jan1["column_2"]))
    q1_eff_jan1_mod = {(c1, c2): m for c1, c2, m in zip(q1_eff_jan1["column_1"], q1_eff_jan1["column_2"], q1_eff_jan1["modifier_indicator"])}

    # Newly deleted as of end of Q4 2026 / Q1 2027 (deletion_date == 2026-12-31 or 2027-01-01 or 2026-12-31 vs active in Q4)
    q4_active = q4_df[q4_df["deletion_date"].isna()]
    q4_active_map = {(c1, c2): m for c1, c2, m in zip(q4_active["column_1"], q4_active["column_2"], q4_active["modifier_indicator"])}
    q1_active = q1_df[q1_df["deletion_date"].isna()]
    q1_active_map = {(c1, c2): m for c1, c2, m in zip(q1_active["column_1"], q1_active["column_2"], q1_active["modifier_indicator"])}

    # Compare CMS additions against Q1 active pairs effective 2027-01-01
    adds_in_q1_eff_jan1 = cms_adds & q1_eff_jan1_pairs
    adds_missing_from_q1 = sorted(cms_adds - q1_eff_jan1_pairs)
    extra_q1_eff_jan1_not_in_adds = sorted((q1_eff_jan1_pairs - cms_adds) - set(cms_ccmi))

    # Compare CMS deletions: deleted pairs should NOT be active in Q1 (deletion_date is populated or absent from active map)
    dels_not_active_q1 = cms_dels - set(q1_active_map)
    dels_still_active_q1 = sorted(cms_dels & set(q1_active_map))
    dels_were_active_q4 = cms_dels & set(q4_active_map)

    # Check CCMI modifier-indicator changes (prior indicator in Q4 active vs new indicator in Q1 effective 2027-01-01)
    ccmi_details = []
    ccmi_matched = 0
    for pair, new_mod in sorted(cms_ccmi.items()):
        old_mod = q4_active_map.get(pair)
        q1_mod = q1_active_map.get(pair) or q1_eff_jan1_mod.get(pair)
        matched = (q1_mod == new_mod) and (old_mod is not None and old_mod != new_mod)
        if matched:
            ccmi_matched += 1
        ccmi_details.append({
            "column_1": pair[0],
            "column_2": pair[1],
            "q4_2026_modifier": old_mod,
            "q1_2027_modifier": q1_mod,
            "cms_delta_modifier": new_mod,
            "matched": matched,
        })

    # Active pairs newly appearing or disappearing between Q4 active and Q1 active
    active_added_diff = set(q1_active_map) - set(q4_active_map)
    active_removed_diff = set(q4_active_map) - set(q1_active_map)

    return {
        "category": category,
        "q4_2026_total_rows": int(len(q4_df)),
        "q4_2026_active_rows": int(len(q4_active)),
        "q4_2026_unique_pairs": int(len(q4_pairs_all)),
        "q1_2027_total_rows": int(len(q1_df)),
        "q1_2027_active_rows": int(len(q1_active)),
        "q1_2027_unique_pairs": int(len(q1_pairs_all)),
        "q1_eff_2027_01_01_rows": int(len(q1_eff_jan1)),
        "active_pairs_added_q4_to_q1": int(len(active_added_diff)),
        "active_pairs_removed_q4_to_q1": int(len(active_removed_diff)),
        "additions_check": {
            "cms_additions_count": len(cms_adds),
            "present_in_q1_eff_2027_01_01": len(adds_in_q1_eff_jan1),
            "missing_from_q1_eff_2027_01_01": len(adds_missing_from_q1),
            "missing_sample": adds_missing_from_q1[:10],
            "extra_q1_eff_jan1_not_in_adds_or_ccmi": len(extra_q1_eff_jan1_not_in_adds),
            "extra_sample": extra_q1_eff_jan1_not_in_adds[:10],
        },
        "deletions_check": {
            "cms_deletions_count": len(cms_dels),
            "were_active_in_q4": len(dels_were_active_q4),
            "inactive_in_q1": len(dels_not_active_q1),
            "still_active_in_q1": len(dels_still_active_q1),
            "still_active_sample": dels_still_active_q1[:10],
        },
        "ccmi_changes_check": {
            "cms_ccmi_count": len(cms_ccmi),
            "verified_transitions": ccmi_matched,
            "details": ccmi_details,
        },
        "reconciled_cleanly": (
            len(adds_missing_from_q1) == 0
            and len(dels_still_active_q1) == 0
            and ccmi_matched == len(cms_ccmi)
        ),
    }


def build_ptp_parquets() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    catalog: list[dict[str, Any]] = []

    # 1. Quarterly delta Parquets (kept alongside as audit artifacts — NOT blindly appended!)
    delta_dfs: dict[str, pd.DataFrame] = {}
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    source_meta: dict[tuple[str, str], list[dict[str, str]]] = {}
    for quarter, eff_dt, category, change_type, rel in PTP_DELTA_SOURCES:
        src = ROOT_DIR / rel
        src_sha = sha256_file(src)
        key = (quarter, category)
        grouped.setdefault(key, [])
        source_meta.setdefault(key, []).append({"filename": src.name, "sha256": src_sha, "change_type": change_type})
        with src.open("r", encoding="cp1252", errors="replace", newline="") as f:
            r = csv.reader(f, delimiter="\t")
            for row in r:
                if is_ama_preamble(row):
                    continue
                break
            for row in r:
                if not any(c.strip() for c in row) or len(row) != 3:
                    continue
                c1, c2, mod = (c.strip() for c in row)
                grouped[key].append({
                    "column_1": c1.upper(),
                    "column_2": c2.upper(),
                    "modifier_indicator": mod,
                    "change_type": change_type,
                    "category": category,
                    "quarter": quarter,
                    "effective_date": eff_dt,
                    "deletion_date": eff_dt if change_type == "deletion" else None,
                    "source_filename": src.name,
                    "source_sha256": src_sha,
                    "completeness_status": "partial",
                    "rule_provenance": "cms_official_public_quarterly_delta",
                })

    for (quarter, category), rows in sorted(grouped.items()):
        df = pd.DataFrame(rows)
        delta_dfs[category] = df
        out_dir = RULES_DIR / "ptp" / quarter
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{category}_quarterly_changes.parquet"
        df.to_parquet(out_path, index=False)
        logging.info("Wrote PTP DELTA (AUDIT) %s/%s: %d rows -> %s", quarter, category, len(df), out_path.relative_to(ROOT_DIR))
        catalog.append({
            "rule_type": "ptp_quarterly_changes",
            "quarter": quarter,
            "category": category,
            "effective_date": "2027-01-01",
            "completeness_status": "partial",
            "warning": "Audit artifact (quarterly additions/deletions/CCMI delta ONLY) — use full table parquet for rule evaluation.",
            "rows": int(len(df)),
            "parquet_path": out_path.relative_to(ROOT_DIR).as_posix(),
            "parquet_bytes": out_path.stat().st_size,
            "parquet_sha256": sha256_file(out_path),
            "sources": source_meta[(quarter, category)],
        })

    # 2. Build all 4 FULL PTP Parquet tables
    full_dfs: dict[tuple[str, str], pd.DataFrame] = {}
    full_status: dict[str, Any] = {}
    all_full_ok = True
    for (quarter, category), (version, q_start, q_end, zrels) in FULL_PTP_EXPECTED.items():
        logging.info("Building FULL PTP %s/%s (%s) from 4 parts...", quarter, category, version)
        fdf, meta = _load_full_ptp_group(quarter, category, version, q_start, q_end, zrels)
        if fdf is None:
            all_full_ok = False
            full_status[f"{quarter}_{category}"] = {"status": "blocked", "meta": meta}
            continue
        out_dir = RULES_DIR / "ptp" / quarter
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{category}.parquet"
        fdf.to_parquet(out_path, index=False)
        out_sha = sha256_file(out_path)
        dup_exact = int(fdf.duplicated(subset=["column_1", "column_2", "effective_date", "deletion_date", "modifier_indicator"]).sum())
        mod_dist = {str(k): int(v) for k, v in fdf["modifier_indicator"].value_counts().to_dict().items()}
        eff_min = str(fdf["effective_date"].dropna().min())
        eff_max = str(fdf["effective_date"].dropna().max())
        del_non_null = int(fdf["deletion_date"].notna().sum())
        del_min = str(fdf["deletion_date"].dropna().min()) if del_non_null else None
        del_max = str(fdf["deletion_date"].dropna().max()) if del_non_null else None
        logging.info("Wrote FULL PTP %s/%s: %d rows (%.2f MB) -> %s", quarter, category, len(fdf), out_path.stat().st_size / (1024 * 1024), out_path.relative_to(ROOT_DIR))

        full_dfs[(quarter, category)] = fdf
        full_status[f"{quarter}_{category}"] = {
            "status": "complete",
            "version": version,
            "rows": int(len(fdf)),
            "active_rows": int(fdf["deletion_date"].isna().sum()),
            "deleted_rows": del_non_null,
            "duplicate_exact_rows": dup_exact,
            "malformed_rows": meta["total_malformed"],
            "modifier_distribution": mod_dist,
            "effective_date_range": {"min": eff_min, "max": eff_max},
            "deletion_date_range": {"min": del_min, "max": del_max},
            "parquet_path": out_path.relative_to(ROOT_DIR).as_posix(),
            "parquet_bytes": out_path.stat().st_size,
            "parquet_sha256": out_sha,
            "sources": meta["sources"],
        }
        catalog.append({
            "rule_type": "ptp",
            "quarter": quarter,
            "category": category,
            "version": version,
            "effective_date": q_start,
            "quarter_end_exclusive": q_end,
            "completeness_status": "complete",
            "rows": int(len(fdf)),
            "active_rows": int(fdf["deletion_date"].isna().sum()),
            "deleted_rows": del_non_null,
            "modifier_distribution": mod_dist,
            "effective_date_range": {"min": eff_min, "max": eff_max},
            "deletion_date_range": {"min": del_min, "max": del_max},
            "duplicate_exact_rows": dup_exact,
            "malformed_rows": meta["total_malformed"],
            "parquet_path": out_path.relative_to(ROOT_DIR).as_posix(),
            "parquet_bytes": out_path.stat().st_size,
            "parquet_sha256": out_sha,
            "sources": meta["sources"],
        })

    # Update 2026_Q4/status.json honestly
    q4_dir = RULES_DIR / "ptp" / "2026_Q4"
    q4_dir.mkdir(parents=True, exist_ok=True)
    q4_complete = full_status.get("2026_Q4_practitioner", {}).get("status") == "complete" and full_status.get("2026_Q4_hospital", {}).get("status") == "complete"
    (q4_dir / "status.json").write_text(json.dumps({
        "quarter": "2026_Q4",
        "rule_type": "ptp",
        "version": "v323r0",
        "completeness_status": "complete" if q4_complete else "blocked",
        "categories": {
            "practitioner": full_status.get("2026_Q4_practitioner"),
            "hospital": full_status.get("2026_Q4_hospital"),
        },
        "updated_utc": datetime.now(timezone.utc).isoformat(),
    }, indent=2) + "\n", encoding="utf-8")

    # 3. TRUE full pair-level reconciliation (Q4 2026 <-> Q1 2027)
    reconciliation_by_cat: dict[str, Any] = {}
    if all_full_ok:
        for cat in ("practitioner", "hospital"):
            logging.info("Running FULL pair-level reconciliation Q4 2026 <-> Q1 2027 for %s...", cat)
            reconciliation_by_cat[cat] = _reconcile_ptp_pair(
                full_dfs[("2026_Q4", cat)],
                full_dfs[("2027_Q1", cat)],
                delta_dfs[cat],
                cat,
            )
            r = reconciliation_by_cat[cat]
            logging.info(
                "  [%s] adds_missing=%d | dels_still_active=%d | ccmi_verified=%d/%d | clean=%s",
                cat,
                r["additions_check"]["missing_from_q1_eff_2027_01_01"],
                r["deletions_check"]["still_active_in_q1"],
                r["ccmi_changes_check"]["verified_transitions"],
                r["ccmi_changes_check"]["cms_ccmi_count"],
                r["reconciled_cleanly"],
            )

    recon_report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "reconciliation_status": "RECONCILED" if (all_full_ok and all(v["reconciled_cleanly"] for v in reconciliation_by_cat.values())) else ("DISCREPANCIES_FOUND" if all_full_ok else "BLOCKED_MISSING_FULL_TABLES"),
        "full_archives_present": 16 if all_full_ok else 0,
        "full_archives_expected": 16,
        "pair_level_reconciliation_performed": all_full_ok,
        "categories": reconciliation_by_cat,
    }
    (RULES_DIR / "ptp_reconciliation_report.json").write_text(json.dumps(recon_report, indent=2) + "\n", encoding="utf-8")
    return catalog, recon_report


def main() -> int:
    setup_logging()
    RULES_DIR.mkdir(parents=True, exist_ok=True)
    mue_catalog = build_mue_parquets()
    ptp_catalog, ptp_recon = build_ptp_parquets()

    ptp_q4_ok = all(d["completeness_status"] == "complete" for d in ptp_catalog if d["rule_type"] == "ptp" and d["quarter"] == "2026_Q4") and sum(1 for d in ptp_catalog if d["rule_type"] == "ptp" and d["quarter"] == "2026_Q4") == 2
    ptp_q1_ok = all(d["completeness_status"] == "complete" for d in ptp_catalog if d["rule_type"] == "ptp" and d["quarter"] == "2027_Q1") and sum(1 for d in ptp_catalog if d["rule_type"] == "ptp" and d["quarter"] == "2027_Q1") == 2

    metadata = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "schema_version": "2.0.0",
        "strict_historical_policy": "NEVER fall back to another quarter when DOS falls outside an available rule quarter's [effective_date, quarter_end_exclusive) window.",
        "available_quarters": {
            "2026_Q4": {
                "start_inclusive": "2026-10-01",
                "end_exclusive": "2027-01-01",
                "mue_status": "complete",
                "ptp_status": "complete" if ptp_q4_ok else "blocked",
            },
            "2027_Q1": {
                "start_inclusive": "2027-01-01",
                "end_exclusive": "2027-04-01",
                "mue_status": "complete",
                "ptp_status": "complete" if ptp_q1_ok else "partial",
            },
        },
        "unavailable_historical_eras": ["2008_Q1..2010_Q4 (not publicly published on CMS archive pages)"],
        "ptp_reconciliation_status": ptp_recon["reconciliation_status"],
        "datasets": mue_catalog + ptp_catalog,
    }
    meta_path = RULES_DIR / "rules_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    logging.info("Rule datasets built. PTP reconciliation status: %s | Metadata -> %s", ptp_recon["reconciliation_status"], meta_path.relative_to(ROOT_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
