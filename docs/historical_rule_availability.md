# Historical NCCI Rule Availability (2008–2010) — Phase 2.5

**Status:** **NOT AVAILABLE** (publicly on official CMS archive pages).

Historical validation of DE-SynPUF (2008–2010) against **historically applicable 2008–2010 NCCI PTP and MUE edit tables** is **explicitly UNSUPPORTED** with currently accessible public CMS downloads.

---

## 1. Official CMS Search Performed (2026-12-23)

### A. Medicare NCCI MUE Archive (Direct Inspection)
- **URL inspected:** `https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edit-mue-archive`
- **HTTP status:** `200 OK`
- **Verified years present on archive page:** `2020`, `2021`, `2022`, `2023`, `2024`, `2025`, `2026`
- **ZIP archive counts by year:**
  - `2020`: 24 ZIPs
  - `2021`: 24 ZIPs
  - `2022`: 30 ZIPs
  - `2023`: 18 ZIPs
  - `2024`: 24 ZIPs
  - `2025`: 21 ZIPs
  - `2026`: 24 ZIPs
- **2008–2010 MUE files found:** **0**

### B. Medicare NCCI PTP Pages (Direct Inspection + `site:cms.gov` Search)
- **URL inspected:** `https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-procedure-procedure-ptp-edits`
- **Verified quarters currently posted:** **Q4 2026 (`v323r0`)** and **Q1 2027 (`v330r0`)** only.
- **`site:cms.gov` searches executed:**
  1. `site:cms.gov "medicare" NCCI PTP archive 2008 2009 2010`
  2. `site:cms.gov "MUE" archive 2008 2009 2010 OR "2020" "medicare-ncci-medically-unlikely-edit-mue-archive"`
- **Findings:** Raw 2008–2010 Medicare PTP quarterly edit tables are **not publicly published** on active CMS web pages. CMS references historical policy guidance in the NCCI Policy Manual Archive and directs historical raw-file inquiries to the official CMS NCCI contact (`NCCIPTPMUE@cms.hhs.gov`).
- Unofficial third-party mirrors were **not** searched or used.

---

## 2. Unavailable Historical Quarters

| Era | Quarters | PTP (Practitioner & OPH) | MUE (Practitioner, OPH & DME) |
|---|---|---|---|
| **2008** | Q1–Q4 2008 | **NOT AVAILABLE** | **NOT AVAILABLE** |
| **2009** | Q1–Q4 2009 | **NOT AVAILABLE** | **NOT AVAILABLE** |
| **2010** | Q1–Q4 2010 | **NOT AVAILABLE** | **NOT AVAILABLE** |

---

## 3. Implications for Phase 3

1. **Do NOT apply Q4 2026 / Q1 2027 rules to 2008–2010 DE-SynPUF claims as historical truth.**
2. In **Strict Historical Accuracy Mode**, any claim with `date_of_service` in `2007–2010` must return `NO_APPLICABLE_RULE_VERSION`.
3. In **Simulation / Throughput Mode** (for benchmarking high-throughput rule execution over `4.74M` Carrier + `791K` Outpatient claims), the engine must explicitly record `simulation_mode = true` and `applied_rule_quarter = "2027_Q1"` (or configured version).
