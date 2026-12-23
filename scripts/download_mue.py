#!/usr/bin/env python3
"""Download official CMS Medicare NCCI Medically Unlikely Edit (MUE) tables.

Official sources:
- Current (Q1 2027): https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edits-mues
- Archive (Q4 2026): https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edit-mue-archive

Supports:
- Practitioner Services MUE (Q1 2027 & Q4 2026 for multi-quarter versioning)
- Facility Outpatient Hospital Services MUE (Q1 2027 & Q4 2026)
- DME Supplier Services MUE (Q1 2027 & Q4 2026)
- Quarterly Additions, Deletions, and Revisions (Q1 2027)

Does not overwrite valid existing archives and never deletes original ZIP files.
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

MUE_FILES = [
    # Q1 2027 (Effective January 1, 2027)
    {
        "dataset": "mue",
        "category": "practitioner",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "full_table",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-practitioner-services-mue-table.zip",
        "dest_dir": "datasets/mue/practitioner",
    },
    {
        "dataset": "mue",
        "category": "hospital",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "full_table",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-facility-outpatient-hospital-services-mue-table.zip",
        "dest_dir": "datasets/mue/hospital",
    },
    {
        "dataset": "mue",
        "category": "dme",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "full_table",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-dme-supplier-services-mue-table.zip",
        "dest_dir": "datasets/mue/dme",
    },
    # Q1 2027 Quarterly Additions, Deletions, and Revisions
    {
        "dataset": "mue",
        "category": "practitioner",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "quarterly_changes",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-practitioner-mue-quarterly-additions-deletions-revisions.zip",
        "dest_dir": "datasets/mue/practitioner",
    },
    {
        "dataset": "mue",
        "category": "hospital",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "quarterly_changes",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-oph-mue-quarterly-additions-deletions-revisions.zip",
        "dest_dir": "datasets/mue/hospital",
    },
    {
        "dataset": "mue",
        "category": "dme",
        "version": "Q1 2027 (Effective 2027-01-01)",
        "type": "quarterly_changes",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-q1-2027-dme-mue-quarterly-additions-deletions-revisions.zip",
        "dest_dir": "datasets/mue/dme",
    },
    # Q4 2026 Archive (Effective October 1, 2026) - for multi-quarter rule versioning
    {
        "dataset": "mue",
        "category": "practitioner",
        "version": "Q4 2026 (Effective 2026-10-01)",
        "type": "full_table",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-2026-q4-practitioner-services-mue-table.zip",
        "dest_dir": "datasets/mue/practitioner",
    },
    {
        "dataset": "mue",
        "category": "hospital",
        "version": "Q4 2026 (Effective 2026-10-01)",
        "type": "full_table",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-2026-q4-facility-outpatient-hospital-services-mue-table.zip",
        "dest_dir": "datasets/mue/hospital",
    },
    {
        "dataset": "mue",
        "category": "dme",
        "version": "Q4 2026 (Effective 2026-10-01)",
        "type": "full_table",
        "url": "https://www.cms.gov/files/zip/medicare-ncci-2026-q4-dme-supplier-services-mue-table.zip",
        "dest_dir": "datasets/mue/dme",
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
    parser = argparse.ArgumentParser(description="Download official CMS Medicare NCCI MUE datasets.")
    parser.add_argument("--no-extract", action="store_true", help="Download archives without extracting.")
    parser.add_argument("--q1-2027-only", action="store_true", help="Download only Q1 2027 tables.")
    parser.add_argument("--retries", type=int, default=3, help="Number of retries per file.")
    args = parser.parse_args()

    items = [m for m in MUE_FILES if not args.q1_2027_only or "Q1 2027" in m["version"]]
    manifest_entries: list[dict] = []
    failures = 0

    for item in items:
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
                logging.error(
                    "EXISTING FILE INVALID (not overwriting): %s. Remove manually to re-download.", rel_path
                )
                failures += 1
                manifest_entries.append({
                    "dataset": item["dataset"],
                    "category": item["category"],
                    "version": item["version"],
                    "type": item["type"],
                    "filename": filename,
                    "relative_path": rel_path,
                    "source_url": item["url"],
                    "status": "error_existing_corrupt",
                    "checked_utc": datetime.now(timezone.utc).isoformat(),
                })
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

    update_manifest(manifest_entries)
    logging.info("MUE download complete. Failures: %d", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
