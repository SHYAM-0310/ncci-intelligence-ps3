# Dataset Inventory — EXL × IIT Madras Shaastra 2027 (PS3)

Generated from verified local files on **2026-12-23** via `python scripts/validate_datasets.py`. Full machine-readable output is stored in [validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/validation_report.json) and download provenance/checksums in [download_manifest.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/download_manifest.json).

No original source files were modified, and no invalid/null records were silently removed.

---

## 1. Collection Summary

| Metric | Value |
|---|---|
| Total core ZIP archives (PTP full + PTP delta + MUE + DE-SynPUF) | **31** (`16` full PTP + `2` PTP delta + `9` MUE + `4` DE-SynPUF) |
| Valid ZIP archives (CRC + SHA-256 verified) | **31 / 31 (100%)** |
| Corrupt ZIP archives | **0** |
| Full PTP archives (`v323r0` Q4 2026 & `v330r0` Q1 2027) | **16 / 16 COMPLETE & RECONCILED** (`9,020,318` total rows) |
| Historical 2008–2010 NCCI rules | **NOT AVAILABLE** (see [historical_coverage_matrix.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/historical_coverage_matrix.md)) |
| Authoritative final inventory & audit | [final_dataset_inventory.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/final_dataset_inventory.md) · [final_dataset_validation_report.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/final_dataset_validation_report.md) |

---

## 2. CMS NCCI MUE Datasets (Downloaded & Validated)

Source pages:
- Q1 2027: `https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edits-mues`
- Q4 2026: `https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edit-mue-archive`

### A. Original Archives (`.zip`)

| Category | Version (Effective) | Original Filename | Size | Integrity | Extracted Members |
|---|---|---|---|---|---|
| Practitioner | Q1 2027 (`2027-01-01`, `_R1`) | `medicare-ncci-q1-2027-practitioner-services-mue-table.zip` | 400.26 KB | OK | 2 (CSV, XLSX) |
| Practitioner | Q1 2027 Changes (`_R`) | `medicare-ncci-q1-2027-practitioner-mue-quarterly-additions-deletions-revisions.zip` | 20.28 KB | OK | 4 (3 TXT, XLSX) |
| Practitioner | Q4 2026 (`2026-10-01`) | `medicare-ncci-2026-q4-practitioner-services-mue-table.zip` | 398.27 KB | OK | 2 (CSV, XLSX) |
| Hospital Outpatient | Q1 2027 (`2027-01-01`, `_R1`) | `medicare-ncci-q1-2027-facility-outpatient-hospital-services-mue-table.zip` | 405.63 KB | OK | 2 (CSV, XLSX) |
| Hospital Outpatient | Q1 2027 Changes (`_R`) | `medicare-ncci-q1-2027-oph-mue-quarterly-additions-deletions-revisions.zip` | 19.76 KB | OK | 4 (3 TXT, XLSX) |
| Hospital Outpatient | Q4 2026 (`2026-10-01`) | `medicare-ncci-2026-q4-facility-outpatient-hospital-services-mue-table.zip` | 402.06 KB | OK | 2 (CSV, XLSX) |
| DME Supplier | Q1 2027 (`2027-01-01`) | `medicare-ncci-q1-2027-dme-supplier-services-mue-table.zip` | 96.62 KB | OK | 2 (CSV, XLSX) |
| DME Supplier | Q1 2027 Changes | `medicare-ncci-q1-2027-dme-mue-quarterly-additions-deletions-revisions.zip` | 17.17 KB | OK | 4 (3 TXT, XLSX) |
| DME Supplier | Q4 2026 (`2026-10-01`) | `medicare-ncci-2026-q4-dme-supplier-services-mue-table.zip` | 95.29 KB | OK | 2 (CSV, XLSX) |

### B. Full MUE Table CSVs (Primary Machine-Readable Rule Tables)

*All 6 full MUE CSV files are encoded in `cp1252`, contain a 7-line AMA copyright preamble before the header row, have **0 missing values**, **0 duplicate rows**, **0 duplicate HCPCS codes**, and **0 malformed rows**.*

| Extracted CSV File | Effective Date | Size | Rows | Cols | MUE Min–Max | Zero-Unit Rows | MAI 1 (Line) | MAI 2 (Policy DOS) | MAI 3 (Clinical DOS) |
|---|---|---|---|---|---|---|---|---|---|
| `MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv` | `2027-01-01` | 922.84 KB | 15,275 | 4 | 0–90,000 | 2,638 | 41 | 5,533 | 9,701 |
| `MCR_MUE_PractitionerServices_Eff_10-01-2026.csv` | `2026-10-01` | 918.61 KB | 15,212 | 4 | 0–90,000 | 2,639 | 41 | 5,493 | 9,678 |
| `MCR_MUE_OutpatientHospitalServices_Eff_01-01-2027_R1.csv` | `2027-01-01` | 930.93 KB | 15,225 | 4 | 0–90,000 | 1,391 | 42 | 6,188 | 8,995 |
| `MCR_MUE_OutpatientHospitalServices_Eff_10-01-2026.csv` | `2026-10-01` | 926.64 KB | 15,162 | 4 | 0–90,000 | 1,392 | 42 | 6,148 | 8,972 |
| `MCR_MUE_DMESupplierServices_Eff_01-01-2027.csv` | `2027-01-01` | 193.29 KB | 3,154 | 4 | 0–9,000 | 927 | 23 | 1,321 | 1,810 |
| `MCR_MUE_DMESupplierServices_Eff_10-01-2026.csv` | `2026-10-01` | 190.51 KB | 3,109 | 4 | 0–9,000 | 920 | 23 | 1,314 | 1,772 |

**Columns (exact normalized names):**
- `HCPCS/ CPT Code`
- `<Category> MUE Values` (e.g., `Practitioner Services MUE Values`, `Outpatient Hospital Services MUE Values`, `DME Supplier Services MUE Values`)
- `MUE Adjudication Indicator`
- `MUE Rationale`

**Quarterly MUE Change TXT (TSV) Files (2 cols: `HCPCS/CPT Code`, `<Category> MUE Values`; 0 missing, 0 duplicates):**

| File | Size | Rows |
|---|---|---|
| `MCR_MUE_PRA_Additions_Eff_01-01-2027.txt` | 2.04 KB | 143 |
| `MCR_MUE_PRA_Deletions_Eff_01-01-2027.txt` | 1.39 KB | 80 |
| `MCR_MUE_PRA_Revisions_Eff_01-01-2027_R1.txt` | 859 B | 19 |
| `MCR_MUE_OPH_Additions_Eff_01-01-2027.txt` | 2.05 KB | 143 |
| `MCR_MUE_OPH_Deletions_Eff_01-01-2027.txt` | 1.39 KB | 80 |
| `MCR_MUE_OPH_Revisions_Eff_01-01-2027_R1.txt` | 866 B | 19 |
| `MCR_MUE_DME_Additions_Eff_01-01-2027.txt` | 1.21 KB | 54 |
| `MCR_MUE_DME_Deletions_Eff_01-01-2027.txt` | 776 B | 9 |
| `MCR_MUE_DME_Revisions_Eff_01-01-2027.txt` | 738 B | 6 |

*(Each MUE table and quarterly change archive also includes a matching `.xlsx` workbook with identical row/column counts — see [validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/validation_report.json).)*

---

## 3. CMS NCCI PTP Datasets

Source page: `https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-procedure-procedure-ptp-edits`

### A. Downloaded Quarterly Change Files (Directly Accessible, No License Gate)

*Format: ZIP containing 3 tab-separated `.txt` files (with 7-line AMA copyright preamble) + 1 combined `.xlsx` workbook. Effective date: `2027-01-01`. All files have **0 missing values**, **0 duplicate rows**, **0 duplicate `(Column 1, Column 2)` keys**, **0 malformed rows**.*

| Archive Filename | Archive Size | Integrity |
|---|---|---|
| `medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions.zip` | 246.35 KB | OK |
| `medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions.zip` | 214.59 KB | OK |

| Extracted TSV File | Size | Rows | Cols | Modifier `0` | Modifier `1` | Modifier `9` |
|---|---|---|---|---|---|---|
| `MCR_NCCI_Additions_Eff_01-01-2027.txt` | 62.11 KB | 4,192 | 3 | 4 | 4,188 | 0 |
| `MCR_NCCI_Deletions_Eff_01-01-2027.txt` | 133.51 KB | 9,066 | 3 | 2,363 | 6,703 | 0 |
| `MCR_NCCI_CCMIChgs_Eff_01-01-2027.txt` | 1,007 B | 19 | 3 | 0 | 19 | 0 |
| `MCR_NCCI_OCE_Additions_Eff_01-01-2027.txt` | 45.15 KB | 3,034 | 3 | 4 | 3,030 | 0 |
| `MCR_NCCI_OCE_Deletions_Eff_01-01-2027.txt` | 125.22 KB | 8,500 | 3 | 728 | 7,772 | 0 |
| `MCR_NCCI_OCE_CCMIChgs_Eff_01-01-2027.txt` | 1,007 B | 19 | 3 | 0 | 19 | 0 |

**Columns (exact normalized names):**
- `Column 1`
- `Column 2`
- `Modifier Indicator 0=not allowed 1= allowed 9= not applicable`

*(Note: Individual `Effective Date` and `Deletion Date` columns are **not** present inside the quarterly change TSVs; all records in these delta files take effect `2027-01-01`. Full historical effective/deletion dates reside in the full quarterly PTP edit files below.)*

### B. Full PTP Quarterly Edit Tables — PENDING Manual Download

All **16** full PTP edit archives (8 for Q1 2027 `v330r0` effective `2027-01-01` + 8 for Q4 2026 `v323r0` effective `2026-10-01`) are **PENDING** because CMS places them behind the **AMA CPT® End User Point and Click License Agreement** (`https://www.cms.gov/license/ama?...`). Exact URLs and steps are documented in [data_sources.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/data_sources.md).

---

## 4. CMS DE-SynPUF Sample 1 (Downloaded & Validated)

Source page: `https://www.cms.gov/data-research/statistics-trends-and-reports/medicare-claims-synthetic-public-use-files/cms-2008-2010-data-entrepreneurs-synthetic-public-use-file-de-synpuf/de10-sample-1`

*All 4 archives passed CRC and SHA-256 verification. Sample 1 only (Samples 2–20 intentionally not downloaded).*

### A. Original Archives (`.zip`)

| Category | Original Filename | Size | Integrity |
|---|---|---|---|
| Carrier Claims (Part 1A) | `DE1_0_2008_to_2010_Carrier_Claims_Sample_1A.zip` | 107.97 MB | OK |
| Carrier Claims (Part 1B) | `DE1_0_2008_to_2010_Carrier_Claims_Sample_1B.zip` | 108.02 MB | OK |
| Inpatient Claims | `de1_0_2008_to_2010_inpatient_claims_sample_1.zip` | 3.97 MB | OK |
| Outpatient Claims | `de1_0_2008_to_2010_outpatient_claims_sample_1.zip` | 32.86 MB | OK |

### B. Extracted CSV Files

| Extracted CSV File | Size | Rows | Cols | Unique `CLM_ID` | Duplicate `CLM_ID` | Duplicate Full Rows | Unique Beneficiaries | Rows w/ ≥1 HCPCS | `CLM_FROM_DT` Range | `CLM_THRU_DT` Range |
|---|---|---|---|---|---|---|---|---|---|---|
| `DE1_0_2008_to_2010_Carrier_Claims_Sample_1A.csv` | 1.15 GB | 2,370,667 | 142 | 2,370,667 | 0 | 0 | 49,278 | 2,354,608 (99.32%) | `20080101`–`20101231` | `20080101`–`20101231` |
| `DE1_0_2008_to_2010_Carrier_Claims_Sample_1B.csv` | 1.15 GB | 2,370,668 | 142 | 2,370,668 | 0 | 0 | 49,349 | 2,354,474 (99.32%) | `20080101`–`20101231` | `20080101`–`20101231` |
| `DE1_0_2008_to_2010_Inpatient_Claims_Sample_1.csv` | 15.92 MB | 66,773 | 81 | 66,705 | **68** (multi-segment) | 0 | 37,780 | **0 (0.00%)** | `20071127`–`20101230` | `20080101`–`20101231` |
| `DE1_0_2008_to_2010_Outpatient_Claims_Sample_1.csv` | 154.32 MB | 790,790 | 76 | 779,815 | **10,975** (multi-segment) | 0 | 85,272 | 753,430 (95.28%) | `20071212`–`20101231` | `20080101`–`20101231` |

### C. Key Missing-Value Findings (Verified)

- **Carrier Claims 1A:** 71 of 142 columns contain nulls (0 columns are 100% null). `DESYNPUF_ID`, `CLM_ID`, `CLM_FROM_DT`, `CLM_THRU_DT` have **0 missing**. `HCPCS_CD_1` missing: 26,720 (1.13%); `HCPCS_CD_2` missing: 1,435,893 (60.57%); `HCPCS_CD_13` missing: 2,364,344 (99.73%).
- **Carrier Claims 1B:** 72 of 142 columns contain nulls (0 columns are 100% null).
- **Inpatient Claims:** 69 of 81 columns contain nulls; **45 columns are 100% null** — specifically **every `HCPCS_CD_1` through `HCPCS_CD_45` column is completely empty**. `CLM_FROM_DT` and `CLM_THRU_DT` each have 68 missing (0.10%). `ICD9_PRCDR_CD_1` has 28,542 missing (42.74%).
- **Outpatient Claims:** 67 of 76 columns contain nulls; **1 column (`HCPCS_CD_45`) is 100% null**. `CLM_FROM_DT` and `CLM_THRU_DT` each have 11,253 missing (1.42%). `HCPCS_CD_1` has 144,530 missing (18.28%). `ICD9_PRCDR_CD_1` has 790,590 missing (99.97%).
- **Duplicate `CLM_ID` note:** Neither Inpatient nor Outpatient has exact duplicate rows (`0`). Repeated `CLM_ID` values reflect CMS multi-`SEGMENT` continuation records for claims with more than 45 revenue-center lines.
