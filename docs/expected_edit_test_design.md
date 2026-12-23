# Expected-Edit Test Dataset Design — CMS-Grounded Fixtures

Machine-readable fixture file: `expected_edit_scenarios.json` *(local artifact `datasets/processed/test_fixtures/expected_edit_scenarios.json`, excluded from public repository)*

**Provenance guarantee:** Every single PTP pair, modifier indicator, MUE limit, MAI code, and effective/deletion transition in `TC-01` through `TC-10` is **programmatically asserted** against the actual downloaded CMS files during `python scripts/validate_phase2.py`. No invented CMS rules exist. Claim payloads themselves are explicitly flagged synthetic test fixtures (`is_synthetic_field: true`, `synthetic_generation_method: "handcrafted_cms_grounded_fixture"`).

---

## Test Scenario Matrix (`TC-01` – `TC-10`)

| ID | Category | CMS Source File (Verified) | Real Rule Referenced | Test DOS | Expected Outcome |
|---|---|---|---|---|---|
| **TC-01** | PTP edit triggered (`mod=0`) | `MCR_NCCI_Additions_Eff_01-01-2027.txt` | Practitioner `("49592", "49591")`, Modifier Ind `0` (eff. `2027-01-01`) | `2027-01-15` | **Deny Column 2 (`49591`)** even though modifier `59` is appended. |
| **TC-02** | PTP edit not triggered (pre-effective) | `MCR_NCCI_Additions_Eff_01-01-2027.txt` | Practitioner `("49592", "49591")`, Modifier Ind `0` (eff. `2027-01-01`) | `2026-12-31` | **Not triggered by Q1 2027 addition** (requires Q4 2026 full PTP archive once downloaded to confirm prior absence). |
| **TC-03** | PTP modifier exception (bypass) | `MCR_NCCI_Additions_Eff_01-01-2027.txt` | Practitioner `("0008U", "0531U")`, Modifier Ind `1` (eff. `2027-01-01`) | `2027-01-10` | **Bypassed** — valid NCCI-associated modifier `XE` appended on `0531U`. |
| **TC-04** | PTP modifier exception (missing mod) | `MCR_NCCI_Additions_Eff_01-01-2027.txt` | Practitioner `("0008U", "0531U")`, Modifier Ind `1` (eff. `2027-01-01`) | `2027-01-10` | **Deny Column 2 (`0531U`)** — modifier `1` requires an NCCI-associated modifier. |
| **TC-05** | MUE limit not exceeded | `MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv` | `99486`, MUE = `4`, MAI = `1 Line Edit` | `2027-01-15` | **Pass** (`4 <= 4`). |
| **TC-06** | MUE **MAI 1** line-level pass | `MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv` | `99486`, MUE = `4`, MAI = `1 Line Edit` | `2027-01-15` | **Pass** — two lines of `3` units each (`3 <= 4` per line) even though DOS sum is `6`. |
| **TC-07** | MUE **MAI 2** DOS policy exceeded | `MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv` | `0001U`, MUE = `1`, MAI = `2 Date of Service Edit: Policy` | `2027-01-15` | **Deny (Policy)** — two lines of `1` unit each sum to `2 > 1` on same DOS (even with modifier `59`). |
| **TC-08** | MUE **MAI 3** DOS clinical exceeded | `MCR_MUE_PractitionerServices_Eff_01-01-2027_R1.csv` | `0002M`, MUE = `1`, MAI = `3 Date of Service Edit: Clinical` | `2027-01-15` | **Deny (Clinical, appealable)** — two lines of `1` unit each sum to `2 > 1` on same DOS. |
| **TC-09** | Rule **effective-date boundary** | Q4 2026 & Q1 2027 DME MUE (+ PRA `1026T` added) | DME `L6034`: Q4 2026 = `2` (MAI `2 Policy`) → Q1 2027 = `5` (MAI `3 Clinical`) | `2026-12-31` vs `2027-01-01` | On `2026-12-31`, `3` units **EXCEEDS** Q4 2026 (`3 > 2`). On `2027-01-01`, `3` units **PASSES** Q1 2027 (`3 <= 5`). |
| **TC-10** | Rule **deletion-date boundary** | Q4 2026 PRA MUE + Q1 2027 PRA/OPH PTP Deletions | PRA MUE `0007M` (`1` in Q4 2026, deleted Q1 2027); PTP PRA `("0007M","96523")` & OPH `("0054T","69990")` | `2026-12-31` vs `2027-01-01` | On `2026-12-31`, `2` units of `0007M` **EXCEEDS** Q4 2026 MUE (`2 > 1`). On `2027-01-01`, **NO ACTIVE MUE RULE** (deleted). |

---

## Full-PTP Archive Status (Updated)

All **16** full CMS NCCI PTP archives (`2026_Q4 v323r0` and `2027_Q1 v330r0`) are **acquired locally and reconciled** according to the existing dataset audit, and are exercised in `tests/test_rule_repository.py` and `tests/test_claim_pipeline.py` (`test_real_cms_end_to_end_tc01_to_tc10`).

Local copies remain excluded from public distribution under applicable AMA CPT® licensing terms; acquisition does not confer redistribution rights.
