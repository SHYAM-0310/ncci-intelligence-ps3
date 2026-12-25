# Submission Manifest — **NCCI INTELLIGENCE**

- **Project Identity:** NCCI INTELLIGENCE (*Clarity in every claim. Precision in every rule.*)
- **Hackathon:** EXL × IIT Madras Shaastra 2027 — Data & AI Hackathon
- **Problem Statement:** PS3 — High-Throughput NCCI Rules Engine + Smart Rule Editor
- **Readiness Status:** Verified complete for local hackathon demonstration (`137/137` backend tests, `tsc` + `vite build`, 5-part live E2E demo, 1M sparse benchmark `< 60s`).

## 1. Submission Documentation Inventory (`docs/submission/`)
1. `docs/submission/PROJECT_OVERVIEW.md`
2. `docs/submission/SYSTEM_ARCHITECTURE.md`
3. `docs/submission/PERFORMANCE_REPORT.md`
4. `docs/submission/DEMO_RECOVERY_PLAN.md`
5. `docs/submission/KNOWN_LIMITATIONS.md`
6. `docs/submission/JUSTIFICATION.md`
7. `docs/submission/SUBMISSION_MANIFEST.md`

Root guides: `README.md`, `DEMO_RUNBOOK.md`, `requirements.txt`, `pytest.ini`, `.gitignore`.

## 2. Official Dataset Inventory, Privacy & Licensing Status
- **Zero PHI / Real Patient Data:** No real patient or protected health information is used anywhere in this project. All claim examples, benchmarks, and UI screenshots use synthetic data (`DEMO-LIVE-001`, DE-SynPUF Sample 1 pools, and documented synthetic overrides).
- **Why datasets are excluded from the public Git repository:** Full CMS NCCI PTP tables require individual human acceptance of the **AMA CPT® End User Point and Click License Agreement**; processed CMS/AMA-derived Parquets and DE-SynPUF archives (`~2.5 GB` extracted) are therefore retained locally only and excluded via `.gitignore` for strict licensing compliance.
- **Full-Data Local Verification:** All **`137/137` test cases pass locally** with all 10 full CMS rule tables present (`0` failures across `15` test modules, including all `34` tests marked `@pytest.mark.licensed_data`). Without the excluded datasets, evaluators can run `python -m pytest -m "not licensed_data" -q` (`103 passed, 34 deselected, 0 failures, 0 errors`).

Local dataset counts (verified before exclusion):
- **CMS NCCI PTP (`2026_Q4 v323r0` & `2027_Q1 v330r0`):** `18` source ZIPs (`16` full + `2` Q1 2027 change), `6` processed Parquets (`4` full = `9,020,318` rows + `2` quarterly-change audit deltas).
- **CMS NCCI MUE (`2026_Q4` & `2027_Q1`):** `33` raw files, `6` processed Parquets (`67,137` rows across `practitioner`, `hospital`, `dme`).
- **CMS DE-SynPUF Sample 1:** `4` source ZIP archives (Carrier `1A`/`1B`, Outpatient, Inpatient).
- **Manifests (included in repo):** `datasets/manifests/master_manifest.json`, `engine_readiness_report.json`, `final_validation_report.json`.
- **Persistent Custom Rules DB:** `datasets/processed/custom_rules/custom_rules.db` (local only, gitignored).

## 3. Technology Stack
- **Backend (`Python 3.11.1`):** `fastapi==0.115.12`, `uvicorn==0.34.2`, `pydantic==2.11.3`, `numpy==1.26.4`, `pyarrow==23.0.1`, `pandas==3.0.5`, `pytest==8.3.5`, `httpx==0.28.1`, stdlib `sqlite3`.
- **Frontend (`Node v22.18.0`):** `react` `^18.3.1`, `react-dom` `^18.3.1`, `typescript` `^5.6.3`, `vite` `^5.4.11` (`8` pages, zero extra UI deps).

## 4. Benchmark Evidence References
- `docs/benchmarks/phase_d_1m_sparse_run1.json` — **`40.0963s`**, `24,939.99 lps`, `0` failed (`PASS`).
- `docs/benchmarks/phase_d_1m_sparse_run2.json` — **`40.4136s`**, `24,744.14 lps`, `0` failed (`PASS`).
- Phase 16 focused HTTP overlay benchmark (`500` claims / `1,500` lines × `3` runs): CMS-only `2.0184s` · Empty overlay `2.1937s` · Published PTP+MUE `2.1520s`.

## 5. Verification & Startup Commands
```powershell
# Backend tests
python -m pytest tests/ -q

# Frontend type-check & production build
Set-Location frontend; npx tsc --noEmit; npm run build; Set-Location ..

# Start backend (isolated demo DB)
$env:EXL_CUSTOM_RULES_DB = "$PWD\tmp\demo_custom_rules.db"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Start frontend
Set-Location frontend; npm run dev -- --host 127.0.0.1
```

## 6. Key Limitations
See `docs/submission/KNOWN_LIMITATIONS.md` (`2008–2010` CMS unavailable, DE-SynPUF synthetic overrides, localhost-only without auth/RBAC, 1M benchmark is CMS-only sparse mode, verbose 1M projected at `~70.15s`, batch API uses `SINGLE_CLAIM` MUE scope, modifier `25` not in `NCCI_ASSOCIATED_MODIFIERS`).
