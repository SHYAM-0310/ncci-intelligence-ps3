# Demo Runbook — EXL × IIT Madras Shaastra 2027 (PS3)

**High-Throughput Rules Engine + Smart Rule Editor**

---

## 1. Project Overview
This runbook walks through starting, verifying, and demonstrating the complete local PS3 solution:
- **High-Throughput Rules Engine:** Evaluates CMS NCCI PTP (`9,020,318` rows) and MUE (`67,137` rows) edits with strict DOS-based quarterly isolation, unified explanations, zero-downtime hot reload, and verified **1,000,000 claim-line sparse benchmark in `40.10s`**.
- **Smart Rule Editor:** Plain-language parsing, duplicate/conflict detection against official CMS & custom rules, bounded impact simulation, explicit approval/publication, immutable version history, and atomic rollback.

---

## 2. Prerequisites
- **Python `3.11+`** (verified on `3.11.1`)
- **Node.js `22+`** and **npm `10+`** (verified on `v22.18.0` / `10.9.3`)
- Processed CMS rule Parquets present under `datasets/processed/rules/ptp/` and `datasets/processed/rules/mue/` (12 files total: 4 full PTP, 2 PTP quarterly-change audit deltas, 6 full MUE).
- **16 GB RAM recommended** (cold load peak ~`2.28 GB`, 1M benchmark peak ~`3.09 GB`).

---

## 3. Environment Setup
```powershell
# Python packages (exact verified versions)
python -m pip install -r requirements.txt

# Frontend packages
Set-Location frontend
npm install
Set-Location ..
```

---

## 4. Backend Startup (Localhost Only)
To keep the persistent custom-rule database clean during demos, set `EXL_CUSTOM_RULES_DB` to a temporary path:

```powershell
$env:EXL_CUSTOM_RULES_DB = "$PWD\tmp\demo_custom_rules.db"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Wait **~15–20 seconds** for startup preload of all 10 CMS rule tables (`9,020,318` PTP rows + `67,137` MUE rows). Keep bound strictly to `127.0.0.1`.

---

## 5. Frontend Startup
In a second PowerShell terminal:

```powershell
Set-Location frontend
npm run dev -- --host 127.0.0.1
```

Open **`http://127.0.0.1:3000/`**. Vite automatically proxies `/api` and `/health` to `http://127.0.0.1:8000`.

---

## 6. API Health Check & Quick Inspection
```powershell
# Health status
Invoke-RestMethod http://127.0.0.1:8000/health | ConvertTo-Json -Depth 5

# Active CMS snapshot metadata
Invoke-RestMethod http://127.0.0.1:8000/api/v1/rules/active | ConvertTo-Json -Depth 5

# OpenAPI / Swagger UI (browser)
# http://127.0.0.1:8000/docs
```

Expected `/health` output: `status: "ok"`, `active_bundle_available: true`, `active_snapshot_id: "cms_ncci_411c090e5cb1"`, `loaded_quarters: ["2026_Q4", "2027_Q1"]`.

---

## 7. NCCI INTELLIGENCE Demonstration Workflow (5-Minute Live Flow)
1. **Intelligence Overview:** Confirm topbar shows `API Online`, `CMS cms_ncci_411c090e5cb1`, `Overlay v0`, **`40.10s`** hero benchmark, `9,020,318` PTP rows, and `67,137` MUE rows.
2. **Live Adjudication (CMS Only Default):** Open **Live Adjudication**, confirm **Mode A — CMS Only** (`apply_custom_overlay: false`) is selected by default, click **Load Demo Sample (Synthetic)** (`DEMO-LIVE-001`), and click **Run Evaluation**. Confirm `NO_DETECTED_EDITS` and `Custom Findings: Off`.
3. **Rule Studio — Parse & Save Draft:** Open **Rule Studio**, click the `[PTP]` preset (`Z1001` with `Z1002`), click **Parse Instruction** (`95% Match · PARSED as PTP_CUSTOM`), and click **Confirm & Save Draft**.
4. **Validation Center:** Open **Validation Center** → **Run Validation**. Confirm verdict **`VALID`** against `cms_ncci_411c090e5cb1`.
5. **Impact Analysis:** Open **Impact Analysis** → **Run Impact Simulation**. Confirm Baseline `0` vs. Proposed `1` SVG chart and `+1` New Custom Edit (`DEMO-SIM-1`).
6. **Approve & Publish:** Click **Approve Version** (`demo_approver`), then **Publish to Overlay** (`demo_publisher`). Overlay advances to **`v1`**.
7. **Live Adjudication & Compare Both Modes:** Return to **Live Adjudication**, load `DEMO-LIVE-001`, select **Mode B — CMS + Published Custom Rules** (`apply_custom_overlay: true`), and click **Compare Both Modes**. Confirm two live API calls: Left `CMS Only` (`0` custom), Right `CMS + Custom` (`+1` `CUSTOM_PTP`, `custom_user_authored`, `rule_key`, `version_id`, `payload_sha256`, `overlay v1`).
8. **Release Management — Rollback:** Open **Release Management**, click **Rollback Here** on `v0` (`CRO-0000-EMPTY`), enter reason `"Demo rollback"`, and confirm. Active overlay becomes **`v2`** (`ROLLED_BACK`, `0` rules).
9. **Post-Rollback Verification:** Return to **Live Adjudication**, run **Mode B** on `DEMO-LIVE-001`, and confirm the rolled-back rule no longer fires (`0` custom findings).
10. **CMS Reference:** Open **CMS Reference** to show all `4` PTP and `6` MUE tables are strictly read-only with no edit/delete controls.

See [docs/submission/DEMO_SCRIPT.md](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/submission/DEMO_SCRIPT.md) for the exact timed 5-minute script.

---

## 8. Benchmark Methodology & Verified Results
Source JSON reports (do not rerun unnecessarily during a live demo):
- [docs/benchmarks/phase_d_1m_sparse_run1.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/benchmarks/phase_d_1m_sparse_run1.json)
- [docs/benchmarks/phase_d_1m_sparse_run2.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/benchmarks/phase_d_1m_sparse_run2.json)

| Metric | Run 1 | Run 2 |
|---|---|---|
| Workload | `1,000,000` lines / `270,251` claims (seed `20270101`) | Identical |
| Mode | Sparse (`include_non_violating=False`) | Sparse (`include_non_violating=False`) |
| **Processing time** | **`40.0963s`** (`PASS` < `60s`) | **`40.4136s`** (`PASS` < `60s`) |
| **Throughput** | **`24,939.99 lines/sec`** | **`24,744.14 lines/sec`** |
| Peak RSS | `3,089.50 MB` | `3,078.48 MB` |
| Cold load / Adj / Gen *(excluded)* | `15.42s` / `2.09s` / `12.97s` | `15.55s` / `1.95s` / `12.23s` |
| Failed claims / Missing SHA-256 | `0` / `0` | `0` / `0` |
| Claim-ID SHA-256 parity | Exact match | Exact match |

*Note: Verbose mode (`include_non_violating=True`, default for single-claim API) was measured at `100K` (`7.01s`, projecting `~70.15s` at `1M`) and was **not** run at `1M`.*

---

## 9. Known Limitations (Honest Judge Talking Points)
- Live claim endpoints (`POST /api/v1/claims/process` and `/batch`) evaluate CMS rules only by default (`apply_custom_overlay: false`). Custom rules fire only when `apply_custom_overlay: true` and published inside the active overlay snapshot, with independent `custom_user_authored` provenance.
- No authentication/RBAC is enabled; keep strictly bound to `127.0.0.1` for local demos.
- Official `2008–2010` CMS NCCI rule archives are not publicly available; DE-SynPUF benchmarks apply documented synthetic overrides for `DOS`, `units`, and `modifiers`.
- Full JSON serialization of all `270,251` claims is excluded from the `40.10s` processing timer (200-claim sample took `0.0675s`).

---

## 10. Troubleshooting
| Symptom | Fix |
|---|---|
| UI shows `API: Unavailable` | Wait ~15–20s after starting `uvicorn` for CMS preload to finish, then click **Refresh**. |
| Port `8000` or `3000` already in use | Stop the prior process or pass `--port 8001` / update `frontend/vite.config.ts` proxy target. |
| CORS error from a different frontend origin | Set `$env:EXL_CORS_ORIGINS = "http://127.0.0.1:5173,http://localhost:5173"` before starting `uvicorn` (never `*`). |
| Approval button disabled or returns `409` | Ensure you ran **both** Validation (`VALID`) and Impact Simulation on the exact current version and active CMS snapshot. |
| Reset demo custom rules cleanly | Stop the backend and delete `$PWD\tmp\demo_custom_rules.db*` (never delete official CMS files). |
