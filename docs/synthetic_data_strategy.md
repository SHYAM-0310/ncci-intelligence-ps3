# Synthetic Field Strategy — DE-SynPUF Enrichment

DE-SynPUF Sample 1 provides realistic synthetic Medicare claim identifiers, beneficiary linkage, dates, HCPCS/CPT codes, ICD-9-CM diagnoses, providers, and payments — but **omits** four fields needed for complete PTP and MUE testing:

1. **Billed Units of Service (`units`)** — mandatory for MUE evaluation.
2. **Procedure Modifiers (`modifier_1..4`)** — required to evaluate PTP Modifier Indicator `1` exceptions.
3. **Line-Level Date of Service** — needed when multi-day claims have distinct service dates per line.
4. **Place of Service (`place_of_service`)** — helpful for routing rules alongside `claim_type`.

---

## Governance Rules (Strictly Enforced)

1. **Original CMS files are immutable.** Files under `datasets/desynpuf/` are never edited.
2. **Clean separation of raw vs synthetic outputs.**
   - Raw unpivoted claims (with nulls preserved): `datasets/processed/normalized_claims/*.parquet` (`is_synthetic_field = False`).
   - Enriched overlay for stress/integration testing: `datasets/processed/synthetic_enrichment/*.parquet` (`is_synthetic_field = True`).
3. **Deterministic & reproducible.** Every line derives its own PRNG state from `SHA-256("{seed}:{claim_line_id}")` (default `seed = 20270101`). Output is invariant to file chunk size, worker count, or row ordering.
4. **Source identifiers preserved.** `claim_id`, `claim_line_id`, `beneficiary_id`, and `procedure_code` are copied verbatim from normalized raw records.
5. **No unsupported clinical claims.** Synthetic modifiers and units are explicitly labeled as *throughput/mechanics test data* — never presented as clinically valid coding.

---

## Enrichment Methodology (v1 — Implemented in `generate_synthetic_enrichment_row`)

Method identifier recorded on every enriched row:
`sha256_seeded_v1(seed=20270101,units=weighted_1_6,mod1=sparse_10pct_ncci_test,pos=claim_type_map,dos=preserve_source_dos)`

| Field | Raw Normalized Value | Synthetic Overlay Distribution | Purpose & Caveat |
|---|---|---|---|
| `claim_line_id` | Derived (`{CLM_ID}-L{idx:02d}` or `{CLM_ID}-S{seg}-L{idx:02d}`) | Copied verbatim | Deterministic line key (not synthetic — derived structurally). |
| `units` | `None` | `85% → 1`, `10% → 2`, `3% → 3`, `2% → uniform 4..6` | Enables MUE rule execution & benchmarking across realistic skewed unit counts. Not derived from CMS paid amounts or clinical dosing. |
| `modifier_1` | `None` | `90% → None`, `5% → "59"`, `2% → "XE"`, `1% → "XP"`, `1% → "XS"`, `1% → "XU"` | Exercises PTP modifier-exception branches in load/integration tests **only**. Not checked against anatomic/clinical appropriateness. |
| `modifier_2..4` | `None` | `None` | Left unpopulated to avoid unnecessary noise in v1. |
| `place_of_service` | `None` | `carrier → "11"` (Office), `outpatient → "22"` (Outpatient Hospital), `inpatient → "21"` (Inpatient Hospital), `dme → "12"` (Home) | Coarse mapping derived directly from source claim file type. |
| `date_of_service` | `CLM_FROM_DT` (or `SEGMENT=1` inherited) | **Preserved as source DOS** by default (`preserve_source_dos`) | Keeps real 2008–2010 date provenance intact. Any DOS shift to 2026–2027 for simulating modern rule evaluation must be performed in a separate opt-in experiment flag and recorded explicitly. |

---

## Why We Do NOT Silently Impute From Paid Amounts or Duplicate Lines

- **Estimating `units` from `LINE_ALOWD_CHRG_AMT`** would require procedure-specific 2008–2010 Medicare fee schedules (not in scope) and would still miscount bundled/capitated/discounted lines.
- **Assigning modifiers "clinically"** without operative notes or ICD-10-CM/CPT descriptors would fabricate medical necessity.
- **Counting duplicate HCPCS lines as `units = 1` each** is a valid *baseline assumption* for raw Carrier/Outpatient claims (since 8.12% of Carrier claims and 20.49% of Outpatient rows repeat an HCPCS code), and should be explicitly labeled whenever used without the synthetic overlay.
