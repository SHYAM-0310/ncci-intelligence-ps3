# DE-SynPUF Sample 1 Quality Report — Phase 2.5

**Overall DE-SynPUF Status:** **COMPLETE & VALIDATED** (`4 / 4` Sample 1 ZIP archives + CSVs verified against SHA-256 and schema checks).

*(Note: Structural limitations such as missing modifiers/units/line DOS/POS and 2008–2010 era are documented honestly below and do not block file-integrity validation.)*

---

## 1. File-Level Integrity & Schema Verification

| Key | Claim Type | ZIP CRC | SHA-256 Matches Manifest | CSV Exists | Cols (Expected / Actual) | Rows | Status |
|---|---|---|---|---|---|---|---|
| `carrier_1a` | `carrier` | OK | `True` | Yes | 142 / 142 | 2,370,667 | **VALIDATED** |
| `carrier_1b` | `carrier` | OK | `True` | Yes | 142 / 142 | 2,370,668 | **VALIDATED** |
| `inpatient_1` | `inpatient` | OK | `True` | Yes | 81 / 81 | 66,773 | **VALIDATED** |
| `outpatient_1` | `outpatient` | OK | `True` | Yes | 76 / 76 | 790,790 | **VALIDATED** |

---

## 2. Source-to-Canonical Field Availability Matrix

| Canonical Field | Carrier `1A`/`1B` | Outpatient `1` | Inpatient `1` |
|---|---|---|---|
| `claim_id` | **Directly available** (`CLM_ID`) | **Directly available** (`CLM_ID`) | **Directly available** (`CLM_ID`) |
| `beneficiary_id` | **Directly available** (`DESYNPUF_ID`) | **Directly available** (`DESYNPUF_ID`) | **Directly available** (`DESYNPUF_ID`) |
| `provider_id` | **Directly available** (`PRF_PHYSN_NPI_{i}`) | **Directly available** (`PRVDR_NUM`) | **Directly available** (`PRVDR_NUM`) |
| `claim_from_date` / `claim_thru_date` | **Directly available** (0% null) | **Directly available** on `SEG=1`; **structurally inherited** on matched `SEG=2`; **missing** on 278 orphan `SEG=2` | **Directly available** on `SEG=1`; **structurally inherited** on all 68 `SEG=2` |
| `date_of_service` (line-level) | **Missing** (proxy: `CLM_FROM_DT`) | **Missing** (proxy: `CLM_FROM_DT`) | **Missing** (proxy: `CLM_FROM_DT`) |
| `procedure_code` (`HCPCS_CD_*`) | **Directly available** (`1..13`, 99.32% rows populated) | **Directly available** (`1..44`, `45` is 100% null; 95.28% rows populated) | **Missing** (all 45 slots 100% null; uses ICD-9-CM & DRG) |
| `diagnosis_codes` (`ICD9_DGNS_CD_*`) | **Directly available** | **Directly available** | **Directly available** |
| `modifier_1..4` | **Missing** → **synthetically enriched** in separate overlay | **Missing** → **synthetically enriched** in separate overlay | **Missing** |
| `units` | **Missing** → **synthetically enriched** in separate overlay | **Missing** → **synthetically enriched** in separate overlay | **Missing** |
| `place_of_service` | **Missing** → **synthetically enriched** in separate overlay | **Missing** → **synthetically enriched** in separate overlay | **Missing** |
| `segment_number` | Not applicable (`None`) | **Directly available** (`SEGMENT`) | **Directly available** (`SEGMENT`) |

---

## 3. Full Institutional `SEGMENT=1` / `SEGMENT=2` Audit (Verified Live)

| File | Total Rows | Unique `CLM_ID` | `SEGMENT=1` Rows | `SEGMENT=2` Rows | `SEG=1` Null `CLM_FROM_DT` | `SEG=2` Null `CLM_FROM_DT` | Orphan `SEG=2` (No `SEG=1`) | Matched Pairs w/ Different `PRVDR_NUM` |
|---|---|---|---|---|---|---|---|---|
| `inpatient_1` | 66,773 | 66,705 | 66,705 | 68 | 0 | **68 (100%)** | **0** | **48 / 68 (70.6%)** |
| `outpatient_1` | 790,790 | 779,815 | 779,537 | 11,253 | 0 | **11,253 (100%)** | **278** | **7,655 / 10,975 (69.7%)** |

### Handling Guarantees Enforced by Our Normalizer

1. **No claim lines silently dropped** — all `SEGMENT=2` HCPCS lines are emitted.
2. **Orphan segments preserved with `date_of_service=None`** — the 278 orphan Outpatient `SEGMENT=2` claims (yielding 11 null-DOS lines in the first 50k-row normalized sample) never receive fabricated dates.
3. **Provider changes between segments preserved verbatim** — because ~70% of multi-segment pairs carry different synthetic `PRVDR_NUM` values across segments (a CMS DE-SynPUF synthesis artifact), each segment preserves its own `PRVDR_NUM` rather than silently overwriting with `SEGMENT=1`.
4. **No invented claim/beneficiary relationships** — date inheritance strictly joins on exact source `CLM_ID`.
