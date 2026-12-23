# Data Dictionary & PS3 Schema Gap Analysis

Plain-language reference for every dataset collected for **EXL Healthcare Payment Integrity Hackathon – PS3: High-Throughput Rules Engine**. Every column name listed below was verified directly from the downloaded CMS source files (see [validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/validation_report.json)).

---

## 1. CMS NCCI Procedure-to-Procedure (PTP) Edits

PTP edits prevent improper payment when two HCPCS/CPT codes that should not normally be billed together (e.g., a comprehensive code and its bundled component, or mutually exclusive codes) are submitted for the same beneficiary on the same date of service.

### A. Verified Schema — Quarterly Change Files (Downloaded)

Files: `MCR_NCCI_Additions_Eff_01-01-2027.txt`, `MCR_NCCI_Deletions_Eff_01-01-2027.txt`, `MCR_NCCI_CCMIChgs_Eff_01-01-2027.txt` (Practitioner) and `MCR_NCCI_OCE_*` equivalents (Hospital Outpatient). Format: tab-separated text (`TXT`) with a 7-line AMA copyright preamble (plus combined `.xlsx`).

| Column Name | Plain-Language Meaning | PS3 Rules Engine Role |
|---|---|---|
| `Column 1` | Primary (payable/comprehensive) 5-character HCPCS/CPT code. | Lookup key part 1 when checking procedure code pairs on a claim. |
| `Column 2` | Secondary (bundled/mutually exclusive) 5-character HCPCS/CPT code. | Lookup key part 2; denied unless a valid modifier exception applies. |
| `Modifier Indicator 0=not allowed 1= allowed 9= not applicable` | Controls whether an NCCI-associated modifier (e.g., `59`, `XE`, `XP`, `XS`, `XU`, or anatomic modifiers) can override the edit. | **`0`** = NEVER allowed to bypass (deny Column 2).<br>**`1`** = Allowed to bypass *only* when an appropriate NCCI-associated modifier is properly appended.<br>**`9`** = Not applicable (edit deleted prior to or on the effective date). |

### B. Full PTP Quarterly Edit Files (PENDING Manual Download)

Full quarterly PTP edit archives (`ccipra-v330r0` / `ccioph-v330r0` and `v323r0`) are gated by the AMA CPT click-through license agreement and are **not yet present locally** — therefore their exact column headers have **not** been locally verified in this repo. Per CMS NCCI documentation, full quarterly PTP tables additionally track edit **effective dates**, **deletion dates** (`*` when active), **in-existence indicator**, and **PTP edit rationale**. Re-run `python scripts/validate_datasets.py` once manually downloaded to verify exact headers, date ranges, and row counts.

---

## 2. CMS NCCI Medically Unlikely Edits (MUEs)

An MUE defines the maximum **units of service (UOS)** a single provider/supplier can report for a single HCPCS/CPT code for the same beneficiary on the same date of service.

Files verified locally (Q1 2027 & Q4 2026):
- Practitioner Services (`MCR_MUE_PractitionerServices_Eff_*.csv`)
- Facility Outpatient Hospital Services (`MCR_MUE_OutpatientHospitalServices_Eff_*.csv`)
- DME Supplier Services (`MCR_MUE_DMESupplierServices_Eff_*.csv`)

Format: `cp1252`-encoded CSV with a 7-line AMA copyright preamble (plus matching `.xlsx`).

| Column Name | Plain-Language Meaning | PS3 Rules Engine Role |
|---|---|---|
| `HCPCS/ CPT Code` | 5-character HCPCS Level I (CPT) or Level II procedure/item code. | Exact rule lookup key per service setting (`practitioner` / `hospital` / `dme`). |
| `Practitioner Services MUE Values` / `Outpatient Hospital Services MUE Values` / `DME Supplier Services MUE Values` | Non-negative integer representing the maximum payable units allowed. **`0`** means the code is not payable/reportable under this setting (e.g., discontinued or inpatient-only/invalid). | Compare claim billed units against this threshold (`units > MUE` triggers edit flag/denial). |
| `MUE Adjudication Indicator` | Tells the claims engine **how** to aggregate and evaluate units. Verified values present in the downloaded files: | **Critical for PS3 adjudication semantics:** |
| ↳ `1 Line Edit` | Evaluate units per **individual claim line**. | Check each claim line independently against `MUE`. |
| ↳ `2 Date of Service Edit: Policy` | Sum units across **all claim lines** with the same beneficiary, provider, HCPCS, and date of service. Hard policy limit (modifier override generally not permitted). | Aggregate total units by `(beneficiary, provider, hcpcs, dos)`; deny if sum > MUE. |
| ↳ `3 Date of Service Edit: Clinical` | Sum units across **all claim lines** with the same beneficiary, provider, HCPCS, and date of service. Clinical benchmark (potentially appealable with documentation). | Aggregate total units by `(beneficiary, provider, hcpcs, dos)`; flag/deny exceeding units subject to clinical review. |
| `MUE Rationale` | CMS reason explaining how the MUE limit was determined (e.g., `CMS Policy`, `Anatomic Consideration`, `Code Descriptor / CPT Instruction`, `Nature of Equipment`, `Published Contractor Policy`, `Prescribing Information`, `Clinical: Data`). | Auditability / explainability payload attached to rule violation outputs. |

*(Quarterly MUE change `.txt` files contain only 2 columns: `HCPCS/CPT Code` and `<Category> MUE Values`.)*

---

## 3. CMS DE-SynPUF Sample 1 (Synthetic Claims, 2008–2010)

### A. Carrier Claims (`Sample_1A.csv` & `Sample_1B.csv` — 142 columns each)

Represents Medicare Part B **non-institutional / physician & supplier** claims (analogous to Practitioner PTP & MUE settings).

| Column / Column Group | Count | Plain-Language Meaning |
|---|---|---|
| `DESYNPUF_ID` | 1 | Synthetic beneficiary identifier (links across Carrier, Inpatient, Outpatient). |
| `CLM_ID` | 1 | Unique claim identifier (0 duplicates inside 1A or 1B). |
| `CLM_FROM_DT` | 1 | Claim start date of service (`YYYYMMDD`). |
| `CLM_THRU_DT` | 1 | Claim end date of service (`YYYYMMDD`). |
| `ICD9_DGNS_CD_1` .. `ICD9_DGNS_CD_8` | 8 | Claim-level ICD-9-CM diagnosis codes. |
| `PRF_PHYSN_NPI_1` .. `PRF_PHYSN_NPI_13` | 13 | Performing physician NPI (synthetic) for each line (up to 13 lines). |
| `TAX_NUM_1` .. `TAX_NUM_13` | 13 | Provider tax ID number (synthetic) for each line. |
| `HCPCS_CD_1` .. `HCPCS_CD_13` | 13 | Procedure/service HCPCS/CPT code for each claim line. |
| `LINE_NCH_PMT_AMT_1` .. `13` | 13 | Medicare payment amount for each line (USD). |
| `LINE_BENE_PTB_DDCTBL_AMT_1` .. `13` | 13 | Part B deductible applied to the line. |
| `LINE_BENE_PRMRY_PYR_PD_AMT_1` .. `13` | 13 | Primary payer paid amount (non-Medicare). |
| `LINE_COINSRNC_AMT_1` .. `13` | 13 | Beneficiary coinsurance amount for the line. |
| `LINE_ALOWD_CHRG_AMT_1` .. `13` | 13 | Medicare allowed charge amount for the line. |
| `LINE_PRCSG_IND_CD_1` .. `13` | 13 | Line processing indicator code (e.g., allowed/denied status). |
| `LINE_ICD9_DGNS_CD_1` .. `13` | 13 | Line-level ICD-9-CM diagnosis code. |

### B. Outpatient Claims (`Sample_1.csv` — 76 columns)

Represents Medicare Part B **institutional outpatient hospital** claims (analogous to Hospital Outpatient PTP & MUE settings).

| Column / Column Group | Count | Plain-Language Meaning |
|---|---|---|
| `DESYNPUF_ID` | 1 | Synthetic beneficiary identifier. |
| `CLM_ID` | 1 | Claim identifier (may repeat across rows when `SEGMENT > 1`). |
| `SEGMENT` | 1 | Continuation segment number (`1`, `2`, ...) for claims exceeding 45 lines. |
| `CLM_FROM_DT` / `CLM_THRU_DT` | 2 | Claim start/end dates of service (`YYYYMMDD`). |
| `PRVDR_NUM` | 1 | Institutional provider number (synthetic CMS CCN). |
| `CLM_PMT_AMT` | 1 | Total Medicare claim payment amount. |
| `NCH_PRMRY_PYR_CLM_PD_AMT` | 1 | Primary payer paid amount. |
| `AT_PHYSN_NPI`, `OP_PHYSN_NPI`, `OT_PHYSN_NPI` | 3 | Attending, operating, and other physician NPIs. |
| `NCH_BENE_BLOOD_DDCTBL_LBLTY_AM` | 1 | Blood deductible liability amount. |
| `ICD9_DGNS_CD_1` .. `10` | 10 | Claim diagnosis codes (ICD-9-CM). |
| `ICD9_PRCDR_CD_1` .. `6` | 6 | Claim procedure codes (ICD-9-CM; sparse in Outpatient — 99.97% null in col 1). |
| `NCH_BENE_PTB_DDCTBL_AMT`, `NCH_BENE_PTB_COINSRNC_AMT` | 2 | Part B deductible and coinsurance amounts. |
| `ADMTNG_ICD9_DGNS_CD` | 1 | Admitting ICD-9-CM diagnosis code. |
| `HCPCS_CD_1` .. `45` | 45 | Revenue center HCPCS/CPT codes (`HCPCS_CD_45` is 100% null in Sample 1). |

### C. Inpatient Claims (`Sample_1.csv` — 81 columns)

Represents Medicare Part A **inpatient hospital** stays.

| Column / Column Group | Count | Plain-Language Meaning |
|---|---|---|
| `DESYNPUF_ID`, `CLM_ID`, `SEGMENT` | 3 | Beneficiary ID, claim ID, continuation segment number. |
| `CLM_FROM_DT`, `CLM_THRU_DT`, `CLM_ADMSN_DT`, `NCH_BENE_DSCHRG_DT` | 4 | Claim period, admission date, and discharge date (`YYYYMMDD`). |
| `PRVDR_NUM`, `AT_PHYSN_NPI`, `OP_PHYSN_NPI`, `OT_PHYSN_NPI` | 4 | Facility provider ID and physician NPIs. |
| `CLM_PMT_AMT`, `NCH_PRMRY_PYR_CLM_PD_AMT`, `CLM_PASS_THRU_PER_DIEM_AMT` | 3 | Claim payment and pass-through per diem amounts. |
| `NCH_BENE_IP_DDCTBL_AMT`, `NCH_BENE_PTA_COINSRNC_LBLTY_AM`, `NCH_BENE_BLOOD_DDCTBL_LBLTY_AM` | 3 | Part A deductibles and coinsurance liability. |
| `CLM_UTLZTN_DAY_CNT` | 1 | Inpatient utilization days count. |
| `CLM_DRG_CD`, `ADMTNG_ICD9_DGNS_CD` | 2 | Diagnosis-Related Group code and admitting diagnosis. |
| `ICD9_DGNS_CD_1` .. `10` | 10 | Diagnosis codes (ICD-9-CM). |
| `ICD9_PRCDR_CD_1` .. `6` | 6 | Inpatient surgical/procedure codes (ICD-9-CM). |
| `HCPCS_CD_1` .. `45` | 45 | **Verified 100% NULL in Inpatient Sample 1** (Medicare Part A inpatient claims are DRG/ICD-9-CM based, not HCPCS/CPT based). |

---

## 4. Verified Schema Gap Analysis for PS3 Validation

The table below maps required PTP/MUE rule inputs against what actually exists in DE-SynPUF Sample 1:

| Required Input for PTP / MUE Validation | Carrier Claims | Outpatient Claims | Inpatient Claims | Impact on PS3 Engine |
|---|---|---|---|---|
| Beneficiary ID (`DESYNPUF_ID`) | Present (0% null) | Present (0% null) | Present (0% null) | Ready for cross-claim DOS aggregation. |
| Claim ID (`CLM_ID`) | Present (unique) | Present (multi-`SEGMENT`) | Present (multi-`SEGMENT`) | Must group Outpatient/Inpatient by `CLM_ID` across segments. |
| Claim Date of Service (`CLM_FROM_DT`, `CLM_THRU_DT`) | Present (0% null) | Present (1.42% null) | Present (0.10% null) | Use as proxy DOS when line DOS is absent. |
| **Line-level Date of Service** | **MISSING** | **MISSING** | **MISSING** | Multi-day claims cannot isolate exact date per line without augmentation/assumption. |
| Procedure Codes (`HCPCS_CD_*`) | Present (13 slots; 99.32% populated) | Present (45 slots; 95.28% populated) | **100% NULL** (ICD-9 only) | NCCI PTP/MUE apply cleanly to Carrier & Outpatient; **not** directly applicable to Inpatient. |
| **CPT/HCPCS Modifiers (e.g., `59`, `XE`, `XP`, `XS`, `XU`, `LT`, `RT`)** | **MISSING** | **MISSING** | **MISSING** | **Critical gap for PTP Modifier Indicator `1`!** Cannot evaluate modifier overrides from raw DE-SynPUF alone. |
| **Billed Units of Service (`UOS`)** | **MISSING** | **MISSING** | **MISSING** | **Critical gap for MUE checks!** Cannot test `units > MUE` directly without synthetic augmentation (or counting duplicate HCPCS lines as `1` unit each, which is a weak proxy). |
| **Place of Service (POS) / Claim Type of Bill (TOB)** | **MISSING** | **MISSING** | **MISSING** | Setting (`practitioner` vs `hospital` vs `dme`) must be inferred from source file (`carrier` vs `outpatient`). |
| Performing Provider NPI per line | Present (`PRF_PHYSN_NPI_1..13`) | Claim-level only (`AT`/`OP`/`OT`) | Claim-level only | Ready for same-provider grouping. |
| **Temporal Rule Alignment (2008–2010 vs 2026–2027)** | Claims: `2008–2010` | Claims: `2007–2010` | Claims: `2007–2010` | Downloaded MUE rules are Q4 2026 & Q1 2027. For testing date-effective rule routing in PS3, claims either need historical 2008–2010 rules or explicitly labeled synthetic test claims with 2026–2027 dates of service. |

> **Data Integrity Commitment:** No missing modifiers, units, or line dates have been fabricated into the raw source datasets. Any synthetic augmentation created during PS3 engine development must be generated separately and explicitly flagged (e.g., `is_synthetic_field = true`).
