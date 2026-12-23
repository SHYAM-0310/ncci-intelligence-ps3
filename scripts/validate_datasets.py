#!/usr/bin/env python3
"""Validate downloaded CMS datasets (MUE, PTP, DE-SynPUF) without modifying originals.

Inspects:
- ZIP archive integrity and SHA-256 verification against docs/download_manifest.json
- Extracted CSV / TXT / XLSX schemas, row counts, missing values, duplicates
- Key domain fields for PS3 (effective/deletion dates, modifier indicators,
  MUE adjudication indicators, dates of service, HCPCS codes, billed units, modifiers)

Writes a machine-readable report to docs/validation_report.json (metadata only).
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl

ROOT_DIR = Path(__file__).resolve().parent.parent
DATASETS_DIR = ROOT_DIR / "datasets"
MANIFEST_PATH = ROOT_DIR / "docs" / "download_manifest.json"
REPORT_PATH = ROOT_DIR / "docs" / "validation_report.json"

csv.field_size_limit(sys.maxsize if sys.maxsize < 2**31 else 2**31 - 1)


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def human_size(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024.0 or unit == "GB":
            return f"{value:.2f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{num_bytes} B"


def normalize_col(name: str) -> str:
    return " ".join(name.replace("\r", " ").replace("\n", " ").split())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict[str, Any]:
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logging.warning("Could not parse %s", MANIFEST_PATH)
    return {"downloads": {}}


def validate_zip(path: Path, manifest_entry: dict[str, Any] | None) -> dict[str, Any]:
    info: dict[str, Any] = {
        "filename": path.name,
        "relative_path": path.relative_to(ROOT_DIR).as_posix(),
        "format": "ZIP",
        "size_bytes": path.stat().st_size,
        "size_human": human_size(path.stat().st_size),
        "source_url": manifest_entry.get("source_url") if manifest_entry else None,
        "download_date_utc": manifest_entry.get("downloaded_utc") if manifest_entry else None,
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad_member = zf.testzip()
            members = [m.filename for m in zf.infolist() if not m.is_dir()]
        info["integrity"] = "OK" if bad_member is None else f"CORRUPT ({bad_member})"
        info["member_count"] = len(members)
        info["members"] = members
    except (zipfile.BadZipFile, OSError) as exc:
        info["integrity"] = f"INVALID ({exc})"
        info["member_count"] = 0
        info["members"] = []

    if manifest_entry and manifest_entry.get("sha256"):
        actual = sha256_file(path)
        info["sha256"] = actual
        info["sha256_matches_manifest"] = actual == manifest_entry["sha256"]
    return info


def is_ama_preamble(row: list[str]) -> bool:
    if not row:
        return True
    joined = " ".join(c.strip() for c in row)
    if not joined:
        return True
    return "Current Procedural Terminology (CPT)" in joined and "American Medical Association" in joined


def read_encoding(path: Path) -> str:
    raw = path.read_bytes()[:65536]
    try:
        raw.decode("utf-8-sig")
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "cp1252"


def inspect_mue_csv(path: Path) -> dict[str, Any]:
    enc = read_encoding(path)
    with path.open("r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.reader(f)
        header: list[str] | None = None
        for row in reader:
            if is_ama_preamble(row):
                continue
            header = row
            break
        if header is None:
            return {"error": "No header row found"}

        cols = [normalize_col(c) for c in header]
        n_cols = len(cols)
        rows = 0
        missing = [0] * n_cols
        seen_rows: set[tuple[str, ...]] = set()
        dup_rows = 0
        seen_codes: set[str] = set()
        dup_codes = 0
        adj_ind = Counter()
        rationales = Counter()
        malformed_rows = 0
        mue_values_non_numeric = 0
        mue_min: int | None = None
        mue_max: int | None = None
        mue_zero_count = 0

        for row in reader:
            if not any(c.strip() for c in row):
                continue
            rows += 1
            if len(row) != n_cols:
                malformed_rows += 1
                row = (row + [""] * n_cols)[:n_cols]
            tup = tuple(c.strip() for c in row)
            if tup in seen_rows:
                dup_rows += 1
            else:
                seen_rows.add(tup)
            for i, val in enumerate(tup):
                if val == "":
                    missing[i] += 1
            if tup[0] in seen_codes:
                dup_codes += 1
            else:
                seen_codes.add(tup[0])
            if n_cols >= 2 and tup[1] != "":
                try:
                    mv = int(float(tup[1]))
                    mue_min = mv if mue_min is None else min(mue_min, mv)
                    mue_max = mv if mue_max is None else max(mue_max, mv)
                    if mv == 0:
                        mue_zero_count += 1
                except ValueError:
                    mue_values_non_numeric += 1
            if n_cols >= 3 and tup[2] != "":
                adj_ind[tup[2]] += 1
            if n_cols >= 4 and tup[3] != "":
                rationales[tup[3]] += 1

    return {
        "filename": path.name,
        "relative_path": path.relative_to(ROOT_DIR).as_posix(),
        "dataset_type": "mue_csv",
        "format": "CSV",
        "encoding": enc,
        "size_bytes": path.stat().st_size,
        "size_human": human_size(path.stat().st_size),
        "rows": rows,
        "columns_count": n_cols,
        "columns_raw": header,
        "columns": cols,
        "missing_values": dict(zip(cols, missing)),
        "duplicate_rows": dup_rows,
        "duplicate_hcpcs_codes": dup_codes,
        "malformed_rows": malformed_rows,
        "mue_value_stats": {
            "min": mue_min,
            "max": mue_max,
            "zero_value_count": mue_zero_count,
            "non_numeric_count": mue_values_non_numeric,
        },
        "adjudication_indicators": dict(adj_ind.most_common()),
        "mue_rationales": dict(rationales.most_common()),
    }


def inspect_ncci_txt(path: Path) -> dict[str, Any]:
    enc = read_encoding(path)
    with path.open("r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        header: list[str] | None = None
        for row in reader:
            if is_ama_preamble(row):
                continue
            header = row
            break
        if header is None:
            return {"error": "No header row found"}

        cols = [normalize_col(c) for c in header]
        n_cols = len(cols)
        rows = 0
        missing = [0] * n_cols
        seen_rows: set[tuple[str, ...]] = set()
        dup_rows = 0
        seen_keys: set[tuple[str, ...]] = set()
        dup_keys = 0
        malformed_rows = 0
        mod_ind = Counter()
        eff_dates_min: str | None = None
        eff_dates_max: str | None = None
        del_dates_non_empty = 0
        del_dates_min: str | None = None
        del_dates_max: str | None = None

        col_low = [c.lower() for c in cols]
        eff_idx = next((i for i, c in enumerate(col_low) if "effective" in c), None)
        del_idx = next((i for i, c in enumerate(col_low) if "deletion" in c), None)
        mod_idx = next((i for i, c in enumerate(col_low) if "modifier" in c), None)
        key_idxs = [0, 1] if (n_cols >= 2 and "column 1" in col_low[0]) else [0]

        for row in reader:
            if not any(c.strip() for c in row):
                continue
            # Skip footnote lines that CMS occasionally appends at EOF
            if len(row) == 1 and len(row[0]) > 40:
                continue
            rows += 1
            if len(row) != n_cols:
                malformed_rows += 1
                row = (row + [""] * n_cols)[:n_cols]
            tup = tuple(c.strip() for c in row)
            if tup in seen_rows:
                dup_rows += 1
            else:
                seen_rows.add(tup)
            for i, val in enumerate(tup):
                if val == "":
                    missing[i] += 1
            key = tuple(tup[i] for i in key_idxs)
            if key in seen_keys:
                dup_keys += 1
            else:
                seen_keys.add(key)
            if mod_idx is not None and tup[mod_idx] != "":
                mod_ind[tup[mod_idx]] += 1
            if eff_idx is not None and tup[eff_idx] != "":
                d = tup[eff_idx]
                eff_dates_min = d if eff_dates_min is None else min(eff_dates_min, d)
                eff_dates_max = d if eff_dates_max is None else max(eff_dates_max, d)
            if del_idx is not None and tup[del_idx] != "" and tup[del_idx] != "*":
                d = tup[del_idx]
                del_dates_non_empty += 1
                del_dates_min = d if del_dates_min is None else min(del_dates_min, d)
                del_dates_max = d if del_dates_max is None else max(del_dates_max, d)

    result: dict[str, Any] = {
        "filename": path.name,
        "relative_path": path.relative_to(ROOT_DIR).as_posix(),
        "dataset_type": "ncci_txt_tsv",
        "format": "TXT (TSV)",
        "encoding": enc,
        "size_bytes": path.stat().st_size,
        "size_human": human_size(path.stat().st_size),
        "rows": rows,
        "columns_count": n_cols,
        "columns": cols,
        "missing_values": dict(zip(cols, missing)),
        "duplicate_rows": dup_rows,
        "duplicate_primary_keys": dup_keys,
        "malformed_rows": malformed_rows,
    }
    if mod_ind:
        result["modifier_indicators"] = dict(mod_ind.most_common())
    if eff_idx is not None:
        result["effective_date_range"] = {"min": eff_dates_min, "max": eff_dates_max}
    if del_idx is not None:
        result["deletion_date_range"] = {
            "non_empty_count": del_dates_non_empty,
            "min": del_dates_min,
            "max": del_dates_max,
        }
    return result


def inspect_xlsx(path: Path) -> dict[str, Any]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            header = None
            data_rows = 0
            for row in ws.iter_rows(values_only=True):
                vals = [str(v).strip() if v is not None else "" for v in row]
                if not any(vals):
                    continue
                if header is None:
                    if is_ama_preamble(vals):
                        continue
                    header = [normalize_col(v) for v in vals]
                else:
                    data_rows += 1
            sheets.append({
                "sheet_name": name,
                "columns_count": len(header) if header else 0,
                "columns": header or [],
                "rows": data_rows,
            })
    finally:
        wb.close()
    return {
        "filename": path.name,
        "relative_path": path.relative_to(ROOT_DIR).as_posix(),
        "dataset_type": "xlsx_workbook",
        "format": "XLSX",
        "size_bytes": path.stat().st_size,
        "size_human": human_size(path.stat().st_size),
        "sheet_count": len(sheets),
        "sheets": sheets,
    }


def inspect_desynpuf_csv(path: Path) -> dict[str, Any]:
    enc = read_encoding(path)
    with path.open("r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            return {"error": "Empty CSV"}
        cols = [c.strip() for c in header]
        n_cols = len(cols)
        col_idx = {c: i for i, c in enumerate(cols)}

        rows = 0
        missing = [0] * n_cols
        malformed_rows = 0
        dup_rows = 0
        seen_row_hashes: set[bytes] = set()
        seen_clm_ids: set[str] = set()
        dup_clm_ids = 0
        seen_benes: set[str] = set()

        from_idx = col_idx.get("CLM_FROM_DT")
        thru_idx = col_idx.get("CLM_THRU_DT")
        clm_idx = col_idx.get("CLM_ID")
        bene_idx = col_idx.get("DESYNPUF_ID")
        from_min: str | None = None
        from_max: str | None = None
        thru_min: str | None = None
        thru_max: str | None = None
        hcpcs_cols = [c for c in cols if "HCPCS" in c.upper()]
        non_empty_hcpcs_rows = 0
        hcpcs_idxs = [col_idx[c] for c in hcpcs_cols]

        for row in reader:
            if not row:
                continue
            rows += 1
            if len(row) != n_cols:
                malformed_rows += 1
                row = (row + [""] * n_cols)[:n_cols]

            row_digest = hashlib.blake2b("\x1f".join(row).encode("utf-8", errors="replace"), digest_size=12).digest()
            if row_digest in seen_row_hashes:
                dup_rows += 1
            else:
                seen_row_hashes.add(row_digest)

            for i, val in enumerate(row):
                if val == "" or val.strip() == "":
                    missing[i] += 1

            if clm_idx is not None:
                cid = row[clm_idx].strip()
                if cid:
                    if cid in seen_clm_ids:
                        dup_clm_ids += 1
                    else:
                        seen_clm_ids.add(cid)
            if bene_idx is not None:
                bid = row[bene_idx].strip()
                if bid:
                    seen_benes.add(bid)

            if from_idx is not None:
                d = row[from_idx].strip()
                if d:
                    from_min = d if from_min is None else min(from_min, d)
                    from_max = d if from_max is None else max(from_max, d)
            if thru_idx is not None:
                d = row[thru_idx].strip()
                if d:
                    thru_min = d if thru_min is None else min(thru_min, d)
                    thru_max = d if thru_max is None else max(thru_max, d)

            if hcpcs_idxs and any(row[i].strip() != "" for i in hcpcs_idxs):
                non_empty_hcpcs_rows += 1

    # Check presence of PS3-critical fields
    upper_cols = [c.upper() for c in cols]
    ps3_field_check = {
        "has_beneficiary_id": "DESYNPUF_ID" in upper_cols,
        "has_claim_id": "CLM_ID" in upper_cols,
        "has_clm_from_dt": "CLM_FROM_DT" in upper_cols,
        "has_clm_thru_dt": "CLM_THRU_DT" in upper_cols,
        "hcpcs_columns_count": len(hcpcs_cols),
        "icd9_dx_columns_count": sum(1 for c in upper_cols if c.startswith("ICD9_DGNS_CD")),
        "icd9_prcdr_columns_count": sum(1 for c in upper_cols if c.startswith("ICD9_PRCDR_CD")),
        "modifier_columns": [c for c in cols if "MOD" in c.upper() or "MDFR" in c.upper()],
        "unit_columns": [c for c in cols if "UNIT" in c.upper() or "QTY" in c.upper() or "SRVC_CNT" in c.upper()],
        "line_dos_columns": [c for c in cols if "LINE" in c.upper() and "DT" in c.upper()],
        "place_of_service_columns": [c for c in cols if "POS" in c.upper() or "PLACE" in c.upper()],
    }

    return {
        "filename": path.name,
        "relative_path": path.relative_to(ROOT_DIR).as_posix(),
        "dataset_type": "desynpuf_csv",
        "format": "CSV",
        "encoding": enc,
        "size_bytes": path.stat().st_size,
        "size_human": human_size(path.stat().st_size),
        "rows": rows,
        "columns_count": n_cols,
        "columns": cols,
        "missing_values": dict(zip(cols, missing)),
        "duplicate_rows_blake2b": dup_rows,
        "duplicate_claim_ids": dup_clm_ids,
        "unique_claim_ids": len(seen_clm_ids),
        "unique_beneficiaries": len(seen_benes),
        "malformed_rows": malformed_rows,
        "rows_with_any_hcpcs": non_empty_hcpcs_rows,
        "service_date_ranges": {
            "CLM_FROM_DT": {"min": from_min, "max": from_max},
            "CLM_THRU_DT": {"min": thru_min, "max": thru_max},
        },
        "ps3_field_check": ps3_field_check,
    }


def main() -> int:
    setup_logging()
    manifest = load_manifest()
    downloads_map = manifest.get("downloads", {})

    archives: list[dict[str, Any]] = []
    data_files: list[dict[str, Any]] = []

    if not DATASETS_DIR.exists():
        logging.error("datasets/ directory not found.")
        return 1

    all_files = sorted(p for p in DATASETS_DIR.rglob("*") if p.is_file() and p.name != ".gitkeep")
    logging.info("Found %d file(s) under datasets/", len(all_files))

    for p in all_files:
        rel = p.relative_to(ROOT_DIR).as_posix()
        suffix = p.suffix.lower()
        if suffix == ".zip":
            logging.info("Validating ZIP: %s", rel)
            archives.append(validate_zip(p, downloads_map.get(rel)))
        elif suffix == ".csv":
            logging.info("Inspecting CSV: %s", rel)
            if "desynpuf" in rel.lower():
                data_files.append(inspect_desynpuf_csv(p))
            else:
                data_files.append(inspect_mue_csv(p))
        elif suffix == ".txt":
            logging.info("Inspecting TXT: %s", rel)
            data_files.append(inspect_ncci_txt(p))
        elif suffix == ".xlsx":
            logging.info("Inspecting XLSX: %s", rel)
            data_files.append(inspect_xlsx(p))
        else:
            logging.info("Skipping unsupported extension: %s", rel)

    pending_manual = [
        v for v in downloads_map.values() if v.get("status") == "pending_manual_ama_license"
    ]

    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total_archives": len(archives),
            "valid_archives": sum(1 for a in archives if a["integrity"] == "OK"),
            "corrupt_archives": sum(1 for a in archives if a["integrity"] != "OK"),
            "total_inspected_data_files": len(data_files),
            "pending_manual_downloads": len(pending_manual),
        },
        "archives": archives,
        "data_files": data_files,
        "pending_manual_downloads": pending_manual,
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    logging.info("=== VALIDATION SUMMARY ===")
    logging.info(
        "Archives: %d total | %d OK | %d corrupt",
        report["summary"]["total_archives"],
        report["summary"]["valid_archives"],
        report["summary"]["corrupt_archives"],
    )
    logging.info("Data files inspected: %d", report["summary"]["total_inspected_data_files"])
    logging.info("Pending manual downloads (AMA license): %d", report["summary"]["pending_manual_downloads"])
    logging.info("Report written to: %s", REPORT_PATH.relative_to(ROOT_DIR))

    return 1 if report["summary"]["corrupt_archives"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
