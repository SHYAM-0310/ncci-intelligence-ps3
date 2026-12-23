# Demo Recovery Plan — **NCCI INTELLIGENCE**

| Scenario | Safe Recovery Steps (Never Modify CMS Data or Persistent DB) |
|---|---|
| **Backend startup failure** | Verify port `8000` is free (`Get-NetTCPConnection -LocalPort 8000`). Confirm `EXL_CUSTOM_RULES_DB` points to a writable temp path (e.g., `$PWD\tmp\demo_custom_rules.db`). Restart `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` and wait ~15–20s. |
| **Frontend startup failure** | Confirm `frontend/node_modules` exists and port `3000` is free. Run `Set-Location frontend; npm run dev -- --host 127.0.0.1`. |
| **Dataset loading failure** | Check that all 12 processed Parquets exist under `datasets/processed/rules/ptp/` and `datasets/processed/rules/mue/`. Never substitute fabricated data. |
| **API connectivity failure (`API Offline`)** | Confirm backend `/health` returns HTTP `200` on `http://127.0.0.1:8000/health`. Wait ~15–20s after startup for CMS preload, then refresh the browser tab. |
| **Empty custom-rule overlay** | Expected on fresh demo DB (`CRO-0000-EMPTY v0`). The UI accurately reports `0 staged custom rules`. Author, validate, simulate, approve, and publish one rule via **Rule Studio** → **Impact Analysis**. |
| **Custom rule validation failure** | If a rule fails as `EXACT_DUPLICATE_CMS` or `INVALID`, use the synthetic test codes in the `[PTP]` preset (`Z1001` / `Z1002`), which do not collide with official CMS tables. Never bypass validation. |
| **Publication failure (`409` / `400`)** | Ensure **both** Validation (`VALID`) and Impact Simulation ran against the exact current version and active CMS snapshot before approving and publishing. |
| **Browser refresh or session loss** | Refresh `http://127.0.0.1:3000/`. All saved rules, versions, and published snapshots persist in the active SQLite demo DB (`EXL_CUSTOM_RULES_DB`). |
| **Rollback verification failure** | Open **Release Management**, confirm the new `ROLLED_BACK` snapshot (`v2`, `0` rules) displays `ACTIVE`, then return to **Live Adjudication** and click **Run Evaluation** again (Mode B). |
| **Clean reset between rehearsals** | Stop backend, delete `$PWD\tmp\demo_custom_rules.db*` (never `datasets/processed/custom_rules/custom_rules.db`), and restart backend. |
