# Five-Minute Live Demo Script — **NCCI INTELLIGENCE**

## Pre-Demo Setup (Run Before Judges Arrive)
```powershell
# Terminal 1 — FastAPI backend with isolated demo DB (keeps persistent DB empty)
$env:EXL_CUSTOM_RULES_DB = "$PWD\tmp\demo_custom_rules.db"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React + Vite frontend
Set-Location frontend
npm run dev -- --host 127.0.0.1
```
Open **`http://127.0.0.1:3000/`** (wait ~15–20s after backend start until topbar shows `API Online`).

---

## Timed Sequence (5:00 Total)

| Time | Page | Exact Action | Expected Visible Result | Backup Explanation if Needed |
|---|---|---|---|---|
| **0:00–0:30** | **Intelligence Overview** | Point out brand mark (*Lineage Fork*), topbar telemetry (`API Online`, `CMS cms_ncci_411c090e5cb1`, `Overlay v0`). | Warm ivory enterprise shell; explicit disclosure that custom overlays are opt-in and isolated from official CMS tables. | Show `GET /health` in browser if UI is refreshing. |
| **0:30–1:10** | **Intelligence Overview** | Walk through **`40.10s`** centerpiece and SVG **1,000,000 Claim-Line Throughput Benchmark**. | Measured `Sparse Run 1 (40.0963s)` & `Run 2 (40.4136s)` inside green `< 60s` SLA zone; dashed amber `Verbose (70.15s projected from 100K)`. | Note cold load, generation, and full serialization are excluded; reference `docs/benchmarks/`. |
| **1:10–1:50** | **Live Adjudication** | Confirm **Mode A — CMS Only** is default → click **Load Demo Sample (Synthetic)** → click **Run Evaluation**. | `NO_DETECTED_EDITS` (`2027_Q1`), CMS snapshot `cms_ncci_411c090e5cb1`, `Custom Findings: Off`. | Explain `DEMO-LIVE-001` is synthetic demo data, not real PHI. |
| **1:50–2:40** | **Rule Studio** → **Validation Center** | Click `[PTP]` preset (`Z1001` with `Z1002`) → **Parse Instruction** → **Confirm & Save Draft** → open **Validation Center** → **Run Validation**. | `95% Match · PARSED as PTP_CUSTOM`, visual `Z1001 → Z1002` node diagram, immutable `CR-*` draft, verdict **`VALID`**. | Highlight deterministic template parser (no LLM, no `eval`/`exec`). |
| **2:40–3:20** | **Impact Analysis** | Click **Run Impact Simulation** → **Approve Version** (`demo_approver`) → **Publish to Overlay** (`demo_publisher`). | Baseline `0` vs. Proposed `1` SVG chart, `+1` New Custom Edit, overlay advances to **`v1`**. | Explain confirmation modals + `Escape` keyboard dismiss + append-only SQLite triggers. |
| **3:20–4:10** | **Live Adjudication** | Click **Load Demo Sample (Synthetic)** → select **Mode B — CMS + Published Custom Rules** → click **Compare Both Modes**. | Two real live API calls: Left `CMS Only` (`0` custom), Right `CMS + Custom` (`+1` `CUSTOM_PTP`, **`custom_user_authored`**, `rule_key`, `version_id`, `payload_sha256`, `overlay v1`). | Point out official CMS findings and counts remain strictly untouched. |
| **4:10–4:40** | **Release Management** → **Live Adjudication** | Click **Rollback Here** on `v0` (`CRO-0000-EMPTY`, reason `"Demo rollback"`) → return to **Live Adjudication** → run **Mode B** on same claim. | New immutable `v2` (`ROLLED_BACK`, `0` rules) becomes `ACTIVE`; custom finding disappears (`0` custom findings). | Emphasize rollback appends a new snapshot and preserves full history. |
| **4:40–5:00** | **CMS Reference** | Briefly show `4` PTP tables (`9,020,318` rows) & `6` MUE tables (`67,137` rows) read-only. | Zero edit/delete controls; `2008–2010` historical gap disclosed cleanly. Close on impact + roadmap. | Mention auth/RBAC as next production hardening step. |

---

## Recovery Steps
- **`API Offline`:** Wait ~15–20s for initial CMS Parquet preload, then click **Refresh**.
- **Reset demo rules:** Stop backend, delete `$PWD\tmp\demo_custom_rules.db*`, restart backend.
- **Port conflict:** Pass `--port 8001` or check existing local Python/Node processes.
