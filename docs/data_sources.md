# Official CMS Data Sources — EXL × IIT Madras Shaastra 2027 (PS3)

All datasets used in this project come exclusively from official Centers for Medicare & Medicaid Services (CMS) public pages. No fabricated datasets, unofficial mirrors, or real patient data are used.

Verification date: **2026-12-23** (`robots.txt` verified at `https://www.cms.gov/robots.txt`; none of the accessed paths are disallowed).

---

## 1. CMS Medicare NCCI Procedure-to-Procedure (PTP) Edits

- **Landing page:** https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits
- **Official PTP page:** https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-procedure-procedure-ptp-edits

### A. Directly Downloadable Files (No License Click-Through Gate)

Downloaded automatically by `python scripts/download_ptp.py`:

| Dataset | Version / Effective Date | Format | Official Download URL | Target Folder |
|---|---|---|---|---|
| Practitioner Services PTP Quarterly Additions, Deletions, and Revisions | Q1 2027 (Effective `2027-01-01`) | ZIP (TXT/TSV + XLSX) | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions.zip` | `datasets/ptp/practitioner/` |
| Hospital Outpatient PTP Quarterly Additions, Deletions, and Revisions | Q1 2027 (Effective `2027-01-01`) | ZIP (TXT/TSV + XLSX) | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions.zip` | `datasets/ptp/hospital/` |

> **Important:** These quarterly change files contain only the Q1 2027 *additions, deletions, and modifier-indicator changes (CCMIs)* — they are **not** the complete multi-million-row PTP edit tables.

### B. Full PTP Quarterly Edit Tables — COMPLETE (Manually Downloaded Under AMA CPT® License)

All **16** full Medicare NCCI PTP edit files were manually downloaded by the user after accepting the **AMA CPT® End User Point and Click License Agreement** (`https://www.cms.gov/license/ama?file=...`), copied from `D:\Workspace\Downloads` (originals retained), extracted without modifying source ZIPs, and reconciled (`RECONCILED`). See exact filenames, SHA-256 checksums, and row counts in [ptp_completeness_report.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/ptp_completeness_report.md).

#### Manual Download Steps

1. Open each link below in a web browser.
2. Read the **AMA CPT® End User Point and Click Agreement** and click **Accept** if your organization/use is covered by the terms.
3. Save the downloaded `.zip` archive (keeping its original filename) into the specified folder.
4. Re-run `python scripts/download_ptp.py` to verify ZIP integrity, record its SHA-256 in `docs/download_manifest.json`, and extract it without deleting the original `.zip`.
5. Re-run `python scripts/validate_datasets.py` to update `docs/validation_report.json`.

#### Q1 2027 Full PTP Tables (`v330r0`, Effective `2027-01-01`; Posted `2026-12-01`)

**Practitioner PTP Edits** → save to `datasets/ptp/practitioner/`:
- Part `f1` (675,047 records; `0001A/0591T -- 25393/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f1.zip`
- Part `f2` (674,880 records; `25394/01810 -- 37236/J2001`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f2.zip`
- Part `f3` (675,176 records; `37237/0075T -- 62287/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f3.zip`
- Part `f4` (616,753 records; `62288/61020 -- U0003/U0004`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-practitioner-ptp-edits-ccipra-v330r0-f4.zip`

**Hospital Outpatient PTP Edits** → save to `datasets/ptp/hospital/`:
- Part `f1` (475,118 records; `0001A/0591T -- 24105/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f1.zip`
- Part `f2` (474,975 records; `24110/0216T -- 36260/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f2.zip`
- Part `f3` (474,870 records; `36261/0213T -- 61558/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f3.zip`
- Part `f4` (446,972 records; `61559/0213T -- U0003/U0004`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-q1-2027-hospital-ptp-edits-ccioph-v330r0-f4.zip`

#### Q4 2026 Full PTP Tables (`v323r0`, Effective `2026-10-01`; Posted `2026-09-02`) — Multi-Quarter Versioning

**Practitioner PTP Edits** → save to `datasets/ptp/practitioner/`:
- Part `f1` (675,157 records; `0001A/0591T -- 25400/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f1.zip`
- Part `f2` (674,914 records; `25405/01810 -- 37238/J2001`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f2.zip`
- Part `f3` (675,035 records; `37239/0075T -- 62291/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f3.zip`
- Part `f4` (612,539 records; `62292/01912 -- U0003/U0004`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-practitioner-ptp-edits-ccipra-v323r0-f4.zip`

**Hospital Outpatient PTP Edits** → save to `datasets/ptp/hospital/`:
- Part `f1` (475,042 records; `0001A/0591T -- 24115/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026-q4-hospital-ptp-edits-ccioph-v323r0-f1.zip`
- Part `f2` (474,962 records; `24116/0213T -- 36400/C8950`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f2.zip`
- Part `f3` (475,041 records; `36405/0213T -- 61564/G0471`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f3.zip`
- Part `f4` (443,837 records; `61566/0213T -- U0003/U0004`):
  `https://www.cms.gov/license/ama?file=/files/zip/medicare-ncci-2026q4-hospital-ptp-edits-ccioph-v323r0-f4.zip`

*(Record counts above are those published by CMS on the official PTP page. All 16 full PTP archives are now acquired locally and reconciled according to the existing audit; local acquisition does not confer redistribution rights.)*

---

## 2. CMS Medicare NCCI Medically Unlikely Edits (MUEs)

- **Official current MUE page (Q1 2027, page last modified `12/22/2026 02:05 PM`):**
  https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edits-mues
- **Official MUE archive page (Q4 2026 and earlier):**
  https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edit-mue-archive

All MUE files below are directly downloadable (no click-through gate) via `python scripts/download_mue.py`:

| Dataset | Version / Effective Date | Posted Date | Official Download URL | Target Folder |
|---|---|---|---|---|
| Practitioner Services MUE Table (`_R1`) | Q1 2027 (`2027-01-01`) | `2026-12-05` | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-practitioner-services-mue-table.zip` | `datasets/mue/practitioner/` |
| Facility Outpatient Hospital Services MUE Table (`_R1`) | Q1 2027 (`2027-01-01`) | `2026-12-05` | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-facility-outpatient-hospital-services-mue-table.zip` | `datasets/mue/hospital/` |
| DME Supplier Services MUE Table | Q1 2027 (`2027-01-01`) | `2026-12-01` | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-dme-supplier-services-mue-table.zip` | `datasets/mue/dme/` |
| Practitioner MUE Quarterly Changes (`_R`) | Q1 2027 (`2027-01-01`) | `2026-12-05` | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-practitioner-mue-quarterly-additions-deletions-revisions.zip` | `datasets/mue/practitioner/` |
| Outpatient Hospital MUE Quarterly Changes (`_R`) | Q1 2027 (`2027-01-01`) | `2026-12-05` | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-oph-mue-quarterly-additions-deletions-revisions.zip` | `datasets/mue/hospital/` |
| DME MUE Quarterly Changes | Q1 2027 (`2027-01-01`) | `2026-12-01` | `https://www.cms.gov/files/zip/medicare-ncci-q1-2027-dme-mue-quarterly-additions-deletions-revisions.zip` | `datasets/mue/dme/` |
| Practitioner Services MUE Table (Archive) | Q4 2026 (`2026-10-01`) | Archive | `https://www.cms.gov/files/zip/medicare-ncci-2026-q4-practitioner-services-mue-table.zip` | `datasets/mue/practitioner/` |
| Facility Outpatient Hospital Services MUE Table (Archive) | Q4 2026 (`2026-10-01`) | Archive | `https://www.cms.gov/files/zip/medicare-ncci-2026-q4-facility-outpatient-hospital-services-mue-table.zip` | `datasets/mue/hospital/` |
| DME Supplier Services MUE Table (Archive) | Q4 2026 (`2026-10-01`) | Archive | `https://www.cms.gov/files/zip/medicare-ncci-2026-q4-dme-supplier-services-mue-table.zip` | `datasets/mue/dme/` |

> **CMS Caveat on Confidential MUEs:** Not all HCPCS/CPT codes have a published MUE. Some MUE values are kept confidential by CMS and are not releasable in public tables.

---

## 3. CMS 2008–2010 DE-SynPUF (Sample 1)

- **Landing page:** https://www.cms.gov/data-research/statistics-trends-and-reports/medicare-claims-synthetic-public-use-files
- **DE-SynPUF overview:** https://www.cms.gov/data-research/statistics-trends-and-reports/medicare-claims-synthetic-public-use-files/cms-2008-2010-data-entrepreneurs-synthetic-public-use-file-de-synpuf
- **Sample 1 page:** https://www.cms.gov/data-research/statistics-trends-and-reports/medicare-claims-synthetic-public-use-files/cms-2008-2010-data-entrepreneurs-synthetic-public-use-file-de-synpuf/de10-sample-1

Downloaded automatically (Sample 1 only) by `python scripts/download_desynpuf.py`:

| Dataset | Coverage | Official Download URL | Target Folder |
|---|---|---|---|
| Carrier Claims Sample 1A | 2008–2010 (Part 1 of 2) | `https://downloads.cms.gov/files/DE1_0_2008_to_2010_Carrier_Claims_Sample_1A.zip` | `datasets/desynpuf/carrier_claims/` |
| Carrier Claims Sample 1B | 2008–2010 (Part 2 of 2) | `https://downloads.cms.gov/files/DE1_0_2008_to_2010_Carrier_Claims_Sample_1B.zip` | `datasets/desynpuf/carrier_claims/` |
| Inpatient Claims Sample 1 | 2008–2010 | `https://www.cms.gov/research-statistics-data-and-systems/downloadable-public-use-files/synpufs/downloads/de1_0_2008_to_2010_inpatient_claims_sample_1.zip` | `datasets/desynpuf/inpatient_claims/` |
| Outpatient Claims Sample 1 | 2008–2010 | `https://www.cms.gov/research-statistics-data-and-systems/downloadable-public-use-files/synpufs/downloads/de1_0_2008_to_2010_outpatient_claims_sample_1.zip` | `datasets/desynpuf/outpatient_claims/` |

*(Note: CMS's Sample 1 HTML page lists the two Carrier links using `http://downloads.cms.gov/...`; our script uses `https://downloads.cms.gov/...`, verified HTTP 200 with identical Content-Length.)*

### Official DE-SynPUF Reference Documentation Links

- **DE 1.0 Codebook (PDF):** `https://www.cms.gov/files/document/de-10-codebook.pdf-0`
- **DE 1.0 Data Users Document (PDF):** `https://www.cms.gov/research-statistics-data-and-systems/downloadable-public-use-files/synpufs/downloads/synpuf_dug.pdf`
- **DE 1.0 FAQ (PDF):** `https://www.cms.gov/files/document/de-10-frequently-asked-questions.pdf`
- **Known CMS page anomaly:** On the Sample 1 page, the "2010 Beneficiary Summary File" link mistakenly points to `de1_0_2010_beneficiary_summary_file_sample_20.zip`. Beneficiary Summary files are not required for this initial PS3 setup.

---

## 4. Machine-Readable Metadata & Audit Reports

- Central Phase 2.5 provenance manifest: [master_manifest.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/master_manifest.json)
- Final automated audit output: [final_validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/final_validation_report.json)
- Download provenance & SHA-256 checksums: [download_manifest.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/download_manifest.json)
- Phase 1 raw inspection report: [validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/validation_report.json)
- Historical 2008–2010 rule availability search log: [historical_rule_availability.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/historical_rule_availability.md)
