#!/usr/bin/env python3
"""Download official CMS Medicare NCCI Procedure-to-Procedure (PTP) files.

Official source:
https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-procedure-procedure-ptp-edits

IMPORTANT LICENSING NOTE:
- CMS publishes the Quarterly Additions, Deletions, and Revisions ZIP files directly
  without a license click-through gate; this script downloads those automatically.
- Full quarterly PTP edit tables (Practitioner v330r0 / v323r0 and Hospital Outpatient
  v330r0 / v323r0, 4 parts each) require explicit human acceptance of the AMA CPT End
  User License Agreement at https://www.cms.gov/license/ama?... .
- This script NEVER bypasses or auto-accepts that license agreement. If you manually
  download the full PTP ZIP archives into datasets/ptp/practitioner/ or
  datasets/ptp/hospital/, re-running this script validates and extracts them without
  deleting the originals.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT_DIR / "docs" / "download_manifest.json"
USER_AGENT = "Mozilla/5.0 (compatible; EXL-PS3-DatasetSetup/1.0)"

# Directly downloadable (no AMA license click-through gate)
DIRECT_PTP_FILES = [
    {
        "dataset": "ptp",
        "category": "practitioner",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "quarterly_changes",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions.zip",
        "dest_dir": "datasets/ptp/practitioner",
    },
    {
        "dataset": "ptp",
        "category": "hospital",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "quarterly_changes",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions.zip",
        "dest_dir": "datasets/ptp/hospital",
    },
]

# Full quarterly PTP files gated by CMS AMA CPT End User License Agreement (manually downloaded)
# Note: expected_filename reflects the actual archive filename served by CMS after AMA acceptance.
MANUAL_LICENSE_GATED_PTP_FILES = [
    # Q1 2027 (v330r0, Effective January 1, 2027; Posted December 1, 2026)
    {
        "category": "practitioner",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f1 (675,047 records: 0001A/0591T -- 25393/G0471)",
        "expected_filename": "ccipra-v330r0-f1_0.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f1.zip",
    },
    {
        "category": "practitioner",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f2 (674,880 records: 25394/01810 -- 37236/J2001)",
        "expected_filename": "ccipra-v330r0-f2.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f2.zip",
    },
    {
        "category": "practitioner",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f3 (675,176 records: 37237/0075T -- 62287/G0471)",
        "expected_filename": "ccipra-v330r0-f3.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f3.zip",
    },
    {
        "category": "practitioner",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f4 (616,753 records: 62288/61020 -- U0003/U0004)",
        "expected_filename": "ccipra-v330r0-f4.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f4.zip",
    },
    {
        "category": "hospital",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f1 (475,118 records: 0001A/0591T -- 24105/G0471)",
        "expected_filename": "ccioph-v330r0-f1.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f1.zip",
    },
    {
        "category": "hospital",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f2 (474,975 records: 24110/0216T -- 36260/G0471)",
        "expected_filename": "ccioph-v330r0-f2.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f2.zip",
    },
    {
        "category": "hospital",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f3 (474,870 records: 36261/0213T -- 61558/G0471)",
        "expected_filename": "ccioph-v330r0-f3.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f3.zip",
    },
    {
        "category": "hospital",
        "version": "Q1 2027 v330r0 (Effective 2027-01-01)",
        "part": "f4 (446,972 records: 61559/0213T -- U0003/U0004)",
        "expected_filename": "ccioph-v330r0-f4.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f4.zip",
    },
    # Q4 2026 (v323r0, Effective October 1, 2026; Posted September 2, 2026)
    {
        "category": "practitioner",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f1 (675,157 records: 0001A/0591T -- 25400/G0471)",
        "expected_filename": "ccipra-v323r0-f1.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f1.zip",
    },
    {
        "category": "practitioner",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f2 (674,914 records: 25405/01810 -- 37238/J2001)",
        "expected_filename": "ccipra-v323r0-f2.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f2.zip",
    },
    {
        "category": "practitioner",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f3 (675,035 records: 37239/0075T -- 62291/G0471)",
        "expected_filename": "ccipra-v323r0-f3.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f3.zip",
    },
    {
        "category": "practitioner",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f4 (612,539 records: 62292/01912 -- U0003/U0004)",
        "expected_filename": "ccipra-v323r0-f4.zip",
        "dest_dir": "datasets/ptp/practitioner",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f4.zip",
    },
    {
        "category": "hospital",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f1 (475,042 records: 0001A/0591T -- 24115/G0471)",
        "expected_filename": "ccioph-v323r0-f1.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026-q4-hospital-ptp-edits-ccioph-v323r0-f1.zip",
    },
    {
        "category": "hospital",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f2 (474,962 records: 24116/0213T -- 36400/C8950)",
        "expected_filename": "ccioph-v323r0-f2.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f2.zip",
    },
    {
        "category": "hospital",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f3 (475,041 records: 36405/0213T -- 61564/G0471)",
        "expected_filename": "ccioph-v323r0-f3.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f3.zip",
    },
    {
        "category": "hospital",
        "version": "Q4 2026 v323r0 (Effective 2026-10-01)",
        "part": "f4 (443,837 records: 61566/0213T -- U0003/U0004)",
        "expected_filename": "ccioph-v323r0-f4.zip",
        "dest_dir": "datasets/ptp/hospital",
        "license_url": "https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f4.zip",
    },
]


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_valid_zip(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            return zf.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


def download_with_retry(url: str, dest_path: Path, retries: int = 3, timeout: int = 120) -> int:
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                with tmp_path.open("wb") as out:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        out.write(chunk)
            if not is_valid_zip(tmp_path):
                tmp_path.unlink(missing_ok=True)
                raise zipfile.BadZipFile(f"Downloaded file failed ZIP integrity check: {dest_path.name}")
            tmp_path.replace(dest_path)
            return status
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, zipfile.BadZipFile) as exc:
            last_err = exc
            tmp_path.unlink(missing_ok=True)
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403, 404):
                raise
            wait = 2 ** attempt
            logging.warning("Attempt %d/%d failed for %s: %s (retrying in %ds)", attempt, retries, url, exc, wait)
            time.sleep(wait)
    raise RuntimeError(f"Failed after {retries} attempts: {url} ({last_err})")


def extract_zip(zip_path: Path, target_subdir: Path) -> list[str]:
    target_subdir.mkdir(parents=True, exist_ok=True)
    extracted: list[str] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            safe_name = Path(member.filename).name
            out_path = target_subdir / safe_name
            if not out_path.exists():
                with zf.open(member, "r") as src, out_path.open("wb") as dst:
                    while True:
                        buf = src.read(1024 * 256)
                        if not buf:
                            break
                        dst.write(buf)
            extracted.append(str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"))
    return extracted


def update_manifest(entries: list[dict]) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {"downloads": {}}
    if MANIFEST_PATH.exists():
        try:
            data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logging.warning("Existing manifest could not be parsed; creating fresh manifest.")
    data.setdefault("downloads", {})
    for entry in entries:
        key = entry["relative_path"]
        data["downloads"][key] = entry
    data["last_updated_utc"] = datetime.now(timezone.utc).isoformat()
    MANIFEST_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Download directly available CMS PTP files and verify manual ones.")
    parser.add_argument("--no-extract", action="store_true", help="Download archives without extracting.")
    parser.add_argument("--retries", type=int, default=3, help="Number of retries per file.")
    args = parser.parse_args()

    manifest_entries: list[dict] = []
    failures = 0

    # 1. Directly accessible PTP quarterly additions/deletions/revisions files
    for item in DIRECT_PTP_FILES:
        dest_dir = ROOT_DIR / item["dest_dir"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        filename = item["url"].rsplit("/", 1)[-1]
        zip_path = dest_dir / filename
        rel_path = str(zip_path.relative_to(ROOT_DIR)).replace("\\", "/")

        if zip_path.exists():
            if is_valid_zip(zip_path):
                logging.info("SKIP (already exists & valid): %s", rel_path)
                status = "skipped_existing_valid"
                http_status = None
            else:
                logging.error("EXISTING FILE INVALID (not overwriting): %s", rel_path)
                failures += 1
                continue
        else:
            logging.info("DOWNLOADING %s -> %s", item["url"], rel_path)
            try:
                http_status = download_with_retry(item["url"], zip_path, retries=args.retries)
                status = "downloaded"
            except Exception as exc:
                logging.error("FAILED %s: %s", filename, exc)
                failures += 1
                manifest_entries.append({
                    "dataset": item["dataset"],
                    "category": item["category"],
                    "version": item["version"],
                    "type": item["type"],
                    "filename": filename,
                    "relative_path": rel_path,
                    "source_url": item["url"],
                    "status": "failed",
                    "error": str(exc),
                    "checked_utc": datetime.now(timezone.utc).isoformat(),
                })
                continue

        extracted: list[str] = []
        if not args.no_extract:
            extract_dir = dest_dir / zip_path.stem
            extracted = extract_zip(zip_path, extract_dir)
            logging.info("EXTRACTED %d file(s) -> %s", len(extracted), extract_dir.relative_to(ROOT_DIR))

        manifest_entries.append({
            "dataset": item["dataset"],
            "category": item["category"],
            "version": item["version"],
            "type": item["type"],
            "filename": filename,
            "relative_path": rel_path,
            "source_url": item["url"],
            "status": status,
            "http_status": http_status,
            "size_bytes": zip_path.stat().st_size,
            "sha256": sha256_file(zip_path),
            "downloaded_utc": datetime.now(timezone.utc).isoformat(),
            "extracted_files": extracted,
        })

    # 2. Check status of AMA-license-gated full PTP edit archives (never bypass license!)
    pending_manual = 0
    for item in MANUAL_LICENSE_GATED_PTP_FILES:
        dest_dir = ROOT_DIR / item["dest_dir"]
        zip_path = dest_dir / item["expected_filename"]
        rel_path = str(zip_path.relative_to(ROOT_DIR)).replace("\\", "/")

        if zip_path.exists() and is_valid_zip(zip_path):
            extracted: list[str] = []
            if not args.no_extract:
                extracted = extract_zip(zip_path, dest_dir / zip_path.stem)
            logging.info("FOUND MANUAL DOWNLOAD (valid): %s", rel_path)
            manifest_entries.append({
                "dataset": "ptp",
                "category": item["category"],
                "version": item["version"],
                "type": "full_table",
                "part": item["part"],
                "filename": item["expected_filename"],
                "relative_path": rel_path,
                "source_url": item["license_url"],
                "status": "present_manual_download",
                "size_bytes": zip_path.stat().st_size,
                "sha256": sha256_file(zip_path),
                "checked_utc": datetime.now(timezone.utc).isoformat(),
                "extracted_files": extracted,
            })
        else:
            pending_manual += 1
            manifest_entries.append({
                "dataset": "ptp",
                "category": item["category"],
                "version": item["version"],
                "type": "full_table",
                "part": item["part"],
                "filename": item["expected_filename"],
                "relative_path": rel_path,
                "source_url": item["license_url"],
                "status": "pending_manual_ama_license",
                "note": "Requires manual click-through acceptance of the AMA CPT End User License Agreement.",
                "checked_utc": datetime.now(timezone.utc).isoformat(),
            })

    update_manifest(manifest_entries)

    if pending_manual:
        logging.warning(
            "%d full PTP archive(s) are PENDING manual download due to CMS's AMA CPT license gate.",
            pending_manual,
        )
        logging.warning("See docs/data_sources.md for exact step-by-step manual download instructions.")
    logging.info("PTP step complete. Automated download failures: %d | Pending manual: %d", failures, pending_manual)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
