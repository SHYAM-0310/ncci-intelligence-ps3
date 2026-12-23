# Deep Dataset Analysis — Phase 2 (EXL × IIT Madras Shaastra 2027, PS3)

All findings below were verified directly against the raw CMS files in `datasets/` (not copied blindly from prior documentation).

---

## 1. CMS NCCI Procedure-to-Procedure (PTP) Edits

### Present Locally (Quarterly Change Files Only — Q1 2027)

| Setting | Archive | Extracted TSV Files | Effective Date | Rows | Modifier `0` | Modifier `1` | Modifier `9` |
|---|---|---|---|---|---|---|---|
| Practitioner | `medicare-ncci-q1-2027-practitioner-ptp-quarterly-additions-deletions-revisions.zip` | `MCR_NCCI_Additions_Eff_01-01-2027.txt` | `2027-01-01` | 4,192 | 4 | 4,188 | 0 |
| Practitioner | *(same)* | `MCR_NCCI_Deletions_Eff_01-01-2027.txt` | `2027-01-01` | 9,066 | 2,363 | 6,703 | 0 |
| Practitioner | *(same)* | `MCR_NCCI_CCMIChgs_Eff_01-01-2027.txt` | `2027-01-01` | 19 | 0 | 19 | 0 |
| Hospital Outpatient | `medicare-ncci-q1-2027-hospital-outpatient-ptp-quarterly-additions-deletions-revisions.zip` | `MCR_NCCI_OCE_Additions_Eff_01-01-2027.txt` | `2027-01-01` | 3,034 | 4 | 3,030 | 0 |
| Hospital Outpatient | *(same)* | `MCR_NCCI_OCE_Deletions_Eff_01-01-2027.txt` | `2027-01-01` | 8,500 | 728 | 7,772 | 0 |
| Hospital Outpatient | *(same)* | `MCR_NCCI_OCE_CCMIChgs_Eff_01-01-2027.txt` | `2027-01-01` | 19 | 0 | 19 | 0 |

**Verified column names:**
- `Column 1` (primary comprehensive/payable HCPCS/CPT code)
- `Column 2` (secondary bundled/mutually exclusive HCPCS/CPT code)
- `Modifier Indicator 0=not allowed 1= allowed 9= not applicable`

**Verified formatting & limitations:**
- All files contain a **7-line AMA copyright preamble** (`cp1252` / UTF-8 compatible) followed by a multi-line quoted header row.
- Individual row-level `Effective Date` and `Deletion Date` columns are **absent** from quarterly change files; the effective date (`2027-01-01`) applies to the entire file.
- `CCMIChgs` files list only the *new* modifier indicator — the *prior* indicator is not included.

### Missing Full PTP Edit Tables (Blocker — Do NOT Reconstruct)

The **16 full quarterly PTP edit archives** are **NOT present** locally because CMS places them behind the AMA CPT® click-through license agreement (`https://www.cms.gov/license/ama?...`):
- **Q1 2027 `v330r0`** (Effective `2027-01-01`): Practitioner `f1..f4` (4 files) + Hospital Outpatient `f1..f4` (4 files)
- **Q4 2026 `v323r0`** (Effective `2026-10-01`): Practitioner `f1..f4` (4 files) + Hospital Outpatient `f1..f4` (4 files)

We explicitly do **not** attempt to reconstruct full PTP tables from the quarterly delta files. Exact manual download steps are in [data_sources.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/data_sources.md).

---

## 2. CMS NCCI Medically Unlikely Edits (MUEs)

### Multi-Quarter Reconciliation (Verified Directly from Raw CSVs)

| Setting | Q4 2026 (`2026-10-01`) | Q1 2027 (`2027-01-01`) | Added | Removed | Net Check | Value Changed | MAI Changed |
|---|---|---|---|---|---|---|---|
| **Practitioner** | 15,212 | 15,275 (`_R1`) | 143 | 80 | `15,212 + 143 − 80 = 15,275` ✓ | 9 | 10 |
| **Hospital Outpatient (OPH)** | 15,162 | 15,225 (`_R1`) | 143 | 80 | `15,162 + 143 − 80 = 15,225` ✓ | 9 | 10 |
| **DME Supplier** | 3,109 | 3,154 | 54 | 9 | `3,109 + 54 − 9 = 3,154` ✓ | 6 | 1 |

Every single Q4 2026 → Q1 2027 delta matches CMS's published quarterly `Additions` and `Deletions` TXT files **to the exact row**.

**Verified Q1 2027 MUE Adjudication Indicator (MAI) counts & meaning:**

| MAI Value | Adjudication Semantics | Practitioner | Hospital OPH | DME |
|---|---|---|---|---|
| **`1 Line Edit`** | Evaluate billed units on each **individual claim line** separately against the MUE value. Multiple lines with the same HCPCS/DOS are *not* summed together. Typically used where appropriate distinct billing can exceed the line limit across separate lines (e.g., distinct anatomic sites with modifier). | 41 | 42 | 23 |
| **`2 Date of Service Edit: Policy`** | Sum billed units across **all claim lines** for the same `(beneficiary, provider, HCPCS, date_of_service)`. **Absolute policy limit** — units above MUE are contrary to statute, regulation, or subregulatory instruction (cannot be bypassed by modifier/appeal for routine clinical exception). | 5,533 | 6,188 | 1,321 |
| **`3 Date of Service Edit: Clinical`** | Sum billed units across **all claim lines** for the same `(beneficiary, provider, HCPCS, date_of_service)`. **Clinical benchmark** — units above MUE are unlikely in normal practice, so excess is denied initially but may be **appealable/reconsidered** with supporting clinical documentation. | 9,701 | 8,995 | 1,810 |

**Notable verified Q4 2026 → Q1 2027 changes (used for multi-quarter boundary tests):**
- `1026T` (Practitioner & OPH): added effective `2027-01-01` (MUE `1`, MAI `2`).
- `0007M` (Practitioner & OPH): deleted effective `2027-01-01` (was MUE `1`, MAI `2` in Q4 2026).
- `0582T` (Practitioner & OPH): MUE changed `0 → 1` (MAI `3`).
- `81206` (Practitioner & OPH): MUE changed `1 → 2` (MAI `3`).
- `37264` (Practitioner & OPH): MAI changed `3 Clinical → 2 Policy`.
- `L6034` (DME): MUE changed `2 → 5` AND MAI changed `2 Policy → 3 Clinical`.

**Data quality:** All 6 full MUE CSVs have `cp1252` encoding, 7-line AMA copyright preamble, **0 missing values**, **0 duplicate rows**, **0 duplicate HCPCS codes**, and **0 malformed rows**.

---

## 3. CMS DE-SynPUF Sample 1 (Chunked Analysis)

| Dataset | Rows | Cols | Unique `CLM_ID` | Multi-Segment Rows (`SEGMENT=2`) | Orphan `SEGMENT=2` (no `SEGMENT=1`) | Null `CLM_FROM_DT` | Rows w/ ≥1 HCPCS |
|---|---|---|---|---|---|---|---|
| Carrier Claims 1A | 2,370,667 | 142 | 2,370,667 | N/A | N/A | 0 | 2,354,608 (99.32%) |
| Carrier Claims 1B | 2,370,668 | 142 | 2,370,668 | N/A | N/A | 0 | 2,354,474 (99.32%) |
| Outpatient Claims 1 | 790,790 | 76 | 779,815 | **11,253** | **278** | **11,253** *(100% of SEG=2)* | 753,430 (95.28%) |
| Inpatient Claims 1 | 66,773 | 81 | 66,705 | **68** | **0** | **68** *(100% of SEG=2)* | **0 (0.00%)** |

### Critical Verified Structural Findings

1. **`SEGMENT=2` continuation rows ALWAYS have null `CLM_FROM_DT` and `CLM_THRU_DT`:**
   - Outpatient: `SEGMENT=1` has **0** nulls; `SEGMENT=2` has **11,253 / 11,253 (100%)** nulls.
   - Inpatient: `SEGMENT=1` has **0** nulls; `SEGMENT=2` has **68 / 68 (100%)** nulls.
   - Furthermore, **`SEGMENT=2` can appear *before* `SEGMENT=1` in CSV order**, so our normalizer performs a lightweight 2-pass `CLM_ID → (CLM_FROM_DT, CLM_THRU_DT)` header index before emitting lines.
   - **278 orphan `SEGMENT=2` rows** in Outpatient Sample 1 have no matching `SEGMENT=1` row anywhere in Sample 1 — their dates remain `None` (never fabricated).
2. **Synthetic provider-ID mismatch across segments (CMS artifact):**
   - Outpatient example `CLM_ID=542952281134897`: `SEGMENT=1` has `PRVDR_NUM=1102BD`, `SEGMENT=2` has `PRVDR_NUM=1101DQ`.
   - Inpatient example `CLM_ID=196591176981110`: `SEGMENT=1` has `PRVDR_NUM=2200MM`, `SEGMENT=2` has `PRVDR_NUM=2200JA`.
   - Documented here so downstream DOS/provider aggregation does not assume segments always share `PRVDR_NUM`.
3. **Line-level density & repeated HCPCS within the same claim (chunked verification):**
   - **Carrier 1A (first 200,000 claims):** `373,054` HCPCS lines (avg `1.87` lines/claim). **`16,247` claims (`8.12%`)** repeat the same HCPCS code across multiple lines. **`250` claims (`0.12%`)** have `>1` performing NPI. `933` lines have a null `PRF_PHYSN_NPI` despite having an HCPCS code.
   - **Outpatient Sample 1 (all 790,790 rows):** `3,774,339` HCPCS lines (`5,618` unique codes). **`162,039` rows (`20.49%`)** repeat at least one HCPCS code within the same row.
4. **HCPCS Code Overlap with Q1 2027 MUE Tables:**
   - **Carrier 1A (first 200k claims):** `3,191 / 4,285` unique HCPCS codes (**74.5%**) and **`317,157 / 373,054` lines (85.0%)** exist in Q1 2027 Practitioner MUE.
   - **Outpatient Sample 1 (full):** `4,624 / 5,618` unique HCPCS codes (**82.3%**) and **`3,468,995 / 3,774,339` lines (91.9%)** exist in Q1 2027 Outpatient Hospital MUE.
5. **Absent fields across ALL DE-SynPUF claim files:** No CPT/HCPCS modifiers, no billed units (`UOS`), no line-level dates of service, and no place-of-service (`POS`) codes exist anywhere in DE-SynPUF Sample 1.
6. **Inpatient Sample 1:** `HCPCS_CD_1..45` are 100% null; uses `CLM_DRG_CD` (100% populated) and `ICD9_PRCDR_CD_1..6` (`38,231` rows populated). Not directly evaluable by HCPCS-keyed NCCI PTP/MUE rules.
