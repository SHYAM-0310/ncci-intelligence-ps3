# Final Dataset Inventory — 100% Core Completion

Authoritative status snapshot of every dataset required for **EXL × IIT Madras Shaastra 2027 — PS3: High-Throughput Rules Engine**. Updated **2026-12-23** after integrating all 16 manually downloaded AMA-CPT-licensed full PTP archives.

- Machine-readable manifest: [master_manifest.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/master_manifest.json)
- Final audit output: [final_validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/final_validation_report.json)
- Engine readiness report: [engine_readiness_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/engine_readiness_report.json)

---

## Core Completion Calculation

$$\text{Completion} = \frac{16\text{ (full PTP)} + 6\text{ (full MUE)} + 4\text{ (DE-SynPUF)} + 1\text{ (processed \& fixtures)}}{16 + 6 + 4 + 1} = \frac{27}{27} = \mathbf{100.0\%}$$

---

## Complete Dataset Matrix

| Dataset | Category | Quarter / Era | Artifacts | Validated | Status |
|---|---|---|---|---|---|
| CMS NCCI PTP — Full Edit Tables (`v323r0`) | Practitioner | `2026_Q4` (`2026-10-01`) | 4 ZIPs + Parquet (`2,637,645` rows) | 4 / 4 | **COMPLETE / VALIDATED** |
| CMS NCCI PTP — Full Edit Tables (`v323r0`) | Hospital Outpatient | `2026_Q4` (`2026-10-01`) | 4 ZIPs + Parquet (`1,868,882` rows) | 4 / 4 | **COMPLETE / VALIDATED** |
| CMS NCCI PTP — Full Edit Tables (`v330r0`) | Practitioner | `2027_Q1` (`2027-01-01`) | 4 ZIPs + Parquet (`2,641,856` rows) | 4 / 4 | **COMPLETE / VALIDATED** |
| CMS NCCI PTP — Full Edit Tables (`v330r0`) | Hospital Outpatient | `2027_Q1` (`2027-01-01`) | 4 ZIPs + Parquet (`1,871,935` rows) | 4 / 4 | **COMPLETE / VALIDATED** |
| CMS NCCI PTP — Quarterly Changes (audit deltas) | Practitioner & Hospital | `2027_Q1` | 2 ZIPs + 2 audit Parquets | 2 / 2 | **VALIDATED (RECONCILED)** |
| CMS NCCI MUE — Full Tables (`6` total) | Practitioner, Hospital, DME | `2026_Q4` & `2027_Q1` | 6 ZIPs + 6 Parquets (`67,137` rows) | 6 / 6 | **COMPLETE / VALIDATED** |
| CMS DE-SynPUF Sample 1 | Carrier `1A`/`1B`, Outpatient, Inpatient | `2008`–`2010` | 4 ZIPs + 4 CSVs | 4 / 4 | **COMPLETE / VALIDATED** |
| Historical CMS NCCI Rules (`2008`–`2010`) | All settings | `2008_Q1`–`2010_Q4` | 0 public CMS files | N/A | **NOT AVAILABLE** |
| Normalized Claims (`normalized_claims/`) | Carrier / OPH / IP samples | `2008`–`2010` slices | 3 Parquets (`342,145` rows) | 3 / 3 | **VALIDATED** |
| Synthetic Enrichment (`synthetic_enrichment/`) | Carrier / OPH overlays | Seed `20270101` | 2 Parquets (`332,145` rows) | 2 / 2 | **VALIDATED** |
| Expected-Edit Test Fixtures (`test_fixtures/`) | `TC-01`–`TC-10` | `2026_Q4` / `2027_Q1` | 1 JSON (`14 / 14` checks passed) | 1 / 1 | **VALIDATED** |
