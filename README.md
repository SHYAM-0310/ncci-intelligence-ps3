# **NCCI INTELLIGENCE** — EXL × IIT Madras Shaastra 2027 (PS3)

*Clarity in every claim. Precision in every rule.*

## 1. Project Overview

Complete local implementation for **Problem Statement 3 (PS3): High-Throughput Rules Engine** in the **EXL × IIT Madras Shaastra 2027 Data & AI Hackathon**.

The system combines:
1. A **High-Throughput CMS NCCI PTP & MUE Rules Engine** processing **1,000,000 claim lines in ~40.1s** (`24,940 lines/sec`) in sparse batch mode on a single laptop against **9.02M real CMS PTP rows** and **67.1K real CMS MUE rows**.
2. A **Smart Rule Editor & Live Adjudication Platform** with deterministic plain-language parsing, read-only CMS/custom duplicate & conflict validation, isolated impact simulation, SQLite append-only versioning, atomic overlay publication/rollback, explicit opt-in live overlay adjudication (`apply_custom_overlay: true`), FastAPI endpoints, and a light-first 8-page React + TypeScript + Vite dashboard.

> **Important scope note:** Official CMS PTP/MUE rule tables are strictly read-only. Live claim endpoints (`POST /api/v1/claims/process` and `/batch`) evaluate **CMS rules only by default** (`apply_custom_overlay: false`). Passing `apply_custom_overlay: true` evaluates the active published custom overlay snapshot as a separate additive pass with locked `custom_user_authored` provenance.

---

## 2. Architecture

```mermaid
flowchart LR
    UI["Smart Rule Editor UI (React + Vite :3000)"] --> API["FastAPI Backend (:8000)"]
    API --> Claims["ClaimProcessingPipeline (Stages 1-7)"]
    API --> Parser["NLRuleParser (Deterministic)"]
    API --> Store["CustomRuleStore (SQLite WAL, Append-Only)"]
    API --> Val["CustomRuleValidator (Read-Only)"]
    API --> Sim["CustomRuleSimulator (Temp Overlay)"]
    API --> Overlay["CustomRuleOverlayManager (Atomic Swap)"]

    Repo["Compact CMS RuleRepository (9.02M PTP + 67.1K MUE)"] --> Claims
    Repo --> Val
    Repo --> Sim
    Store --> Val
    Store --> Overlay
```

---

## 3. Major Capabilities

- **Quarter-Aware CMS Rules Engine (Stages 1–7):**
  - Compact NumPy-backed PTP storage with collision-free 40-bit packed keys (`176.73 MB` total across all 4 full PTP tables), lazy `PTPRule` materialization, and pre-warmed integer-keyed adjacency (`8.05M` edges).
  - Strict DOS-based quarter resolution (`2026_Q4`: `2026-10-01`..`2026-12-31`, `2027_Q1`: `2027-01-01`..`2027-03-31`); rejects historical `2008–2010` DOS unless explicit `simulation_quarter` is supplied.
  - Ordered `(Column 1, Column 2)` PTP evaluation honoring modifier indicators `0` / `1` / `9`, `NEEDS_MODIFIER_VALIDATION`, and `BYPASSED_CONFLICT`.
  - Category-isolated (`practitioner` / `hospital` / `dme`) MUE evaluation honoring MAI `1` (line), MAI `2` (DOS policy), and MAI `3` (DOS clinical).
  - Unified traceable explanations with provenance SHA-256 checksums, plus opt-in sparse batch mode (`include_non_violating=False`).
  - Zero-downtime atomic hot reload (`RuleHotReloadManager`) with pinned batch snapshots and concurrent-reload protection.
- **FastAPI Layer (Stages 8 & 10E):** `/health`, `/api/v1/claims/*`, `/api/v1/rules/*`, and 14 `/api/v1/custom-rules/*` endpoints with Pydantic v2 (`extra="forbid"`), path redaction, and conservative CORS.
- **Smart Rule Editor (Stages 10B–10F):**
  - Deterministic stdlib NL parser (`PARSED` / `NEEDS_CLARIFICATION` / `UNSUPPORTED`; no LLM, `eval`, or SQL).
  - Read-only duplicate & conflict validator against CMS and custom rules (reversed PTP pairs reported as warnings; missing historical quarters reported as blockers).
  - Bounded (`≤ 500` claims) before/after impact simulator and immutable SQLite-persisted custom overlay publication & rollback.
  - 8-page light-first **NCCI INTELLIGENCE** React + TypeScript + Vite platform (`Intelligence Overview`, `Live Adjudication`, `Rule Studio`, `Impact Analysis`, `Rule Library`, `Validation Center`, `Release Management`, `CMS Reference`).

---

## 4. Technology Stack (Exact Verified Versions)

- **Python `3.11.1`:** `pandas==3.0.5`, `pyarrow==23.0.1`, `numpy==1.26.4`, `fastapi==0.115.12`, `uvicorn==0.34.2`, `pydantic==2.11.3`, `pytest==8.3.5`, `httpx==0.28.1`, `openpyxl==3.1.5`, `requests==2.32.5`, `beautifulsoup4==4.13.4`, stdlib `sqlite3` (`3.39.4`, WAL mode).
- **Frontend (`frontend/`):** Node.js `v22.18.0`, npm `10.9.3`, React `18.3.1`, TypeScript `5.6.3`, Vite `5.4.21`.

---

## 5. Dataset Summary

| Dataset | Status | Details |
|---|---|---|
| **CMS NCCI PTP** (`2026_Q4 v323r0` & `2027_Q1 v330r0`) | **COMPLETE** | `16` full archives (+ `2` Q1 2027 quarterly change archives); **`9,020,318` rows** across 4 full Parquets + 2 audit delta Parquets (`RECONCILED`) |
| **CMS NCCI MUE** (`2026_Q4` & `2027_Q1`) | **COMPLETE** | `6` full tables (`67,137` rows) across `practitioner`, `hospital`, and `dme` |
| **CMS DE-SynPUF Sample 1** (`2008–2010`) | **COMPLETE** | `4` archives (Carrier `1A`/`1B`, Outpatient, Inpatient) used as seed pools for benchmark claims |
| **Historical NCCI (`2008–2010`)** | **NOT AVAILABLE** | Not publicly published by CMS; strict mode rejects `2008–2010` DOS |

See full provenance and validation reports in [docs/](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/) and [datasets/manifests/](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/).

---

## 6. Verified 1,000,000 Claim-Line Benchmark Evidence

Source reports: [phase_d_1m_sparse_run1.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/benchmarks/phase_d_1m_sparse_run1.json) and [phase_d_1m_sparse_run2.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/benchmarks/phase_d_1m_sparse_run2.json).  
Hardware: Intel Core i7-12650H (10C/16T), 15.65 GB RAM, Windows 11, Python `3.11.1`, seed `20270101` (`270,251` claims / `1,000,000` lines across `practitioner`/`hospital` and `2026_Q4`/`2027_Q1`).

| Metric | Run 1 (`PASS`) | Run 2 (`PASS`) |
|---|---|---|
| Mode | Sparse (`include_non_violating=False`) | Sparse (`include_non_violating=False`) |
| **Processing time (1M lines)** | **`40.0963s`** | **`40.4136s`** |
| **Throughput** | **`24,939.99 lines/sec`** | **`24,744.14 lines/sec`** |
| Target (`< 60.0s` / `≥ 16,666.67 lps`) | **`PASS`** (`19.90s` headroom) | **`PASS`** (`19.59s` headroom) |
| Cold load / Adj pre-warm / Gen *(excluded)* | `15.42s` / `2.09s` / `12.97s` | `15.55s` / `1.95s` / `12.23s` |
| Peak RSS | `3,089.50 MB` | `3,078.48 MB` |
| Emitted / Skipped explanations | `214,951` / `905,107` | `214,951` / `905,107` |
| Claim-ID SHA-256 parity | Exact match (`0` failed) | Exact match (`0` failed) |
| Fired edits (`PTP`, `MAI1/2/3`, `unres`) | `144,849` / `7,441` / `7,994` / `35,268` / `19,399` | Identical |

> **Measured vs. projected distinction:** The `< 60s` target is **measured and passed in opt-in sparse batch mode**. Default **verbose** mode (`include_non_violating=True`) was **not** benchmarked at 1M lines; its 100K measurement (`7.01s`, `14,255.63 lines/sec`) projects to `~70.15s` at 1M. Cold rule load, adjacency warm-up, dataset generation, and full JSON serialization of all `270,251` claims are reported separately and excluded from the `40.10s` processing timer.

---

## 7. Quickstart & Verification

```powershell
# Install exact Python dependencies
python -m pip install -r requirements.txt

# Install frontend dependencies
Set-Location frontend; npm install; Set-Location ..

# Start FastAPI backend (bound strictly to 127.0.0.1; ~15s initial load)
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Start React + Vite frontend (http://127.0.0.1:3000)
Set-Location frontend; npm run dev -- --host 127.0.0.1
```

See [DEMO_RUNBOOK.md](file:///d:/Workspace/Projects/EXL_HACKATHON/DEMO_RUNBOOK.md) and [docs/submission/](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/submission/) for the complete submission package, five-minute demo script, architecture, performance report, judge Q&A, and manifest.

Verified status:
- `python -m pytest tests/ -q` → **`137 passed`** across `15` test modules (including live custom-overlay integration tests)
- Frontend `npx tsc --noEmit && npm run build` → exit `0` (`849ms`)
- Phase 18 live 5-part browser E2E demonstration → **5/5 passed** (`0` console/page/HTTP ≥ 400 errors; `1920×1080` & `1366×768`)

Focused Phase 16 custom-overlay HTTP benchmark (`500` claims / `1,500` lines × `3` runs via `TestClient`): CMS-only `2.0184s` · Empty overlay `2.1937s` · Published PTP+MUE overlay `2.1520s` (`525` custom findings, `0` failed claims).

---

## 8. Known Limitations

1. **Opt-in custom overlay integration:** Live `/api/v1/claims/process` and `/batch` run CMS rules only by default (`apply_custom_overlay: false`). Custom rules fire only when `apply_custom_overlay: true` and published inside the active overlay snapshot; they never modify official CMS findings.
2. **Localhost-only, no authentication/RBAC:** All API endpoints (including `POST /api/v1/rules/reload` and custom-rule approval/publish/rollback) are unauthenticated; keep bound to `127.0.0.1`.
3. **Historical CMS data gap:** Official `2008–2010` CMS NCCI tables are not publicly available. DE-SynPUF benchmarks use documented synthetic overrides for `DOS`, `units`, and `modifiers`.
4. **Verbose 1M unmeasured:** Only sparse batch mode was measured at `1,000,000` lines; verbose mode is projected at `~70.15s`.
5. **SQLite & frontend tests:** Single-host SQLite is used for custom rules; frontend has TypeScript + Vite build + live E2E verification (no Vitest unit suite).

---

## 9. AI-Tool Use Disclosure

AI-assisted development tools (**ChatGPT**, **Claude Code**, and **Antigravity**) were used collectively for development assistance during this project.

**Runtime AI Distinction:**
- `NLRuleParser` is **deterministic and template-based** (Python stdlib regex/templates).
- `PTPEvaluator`, `MUEEvaluator`, and `QuarterResolver` implement **deterministic application logic**.
- **No generative AI or LLM runs at runtime** or makes authoritative CMS adjudication decisions.

*(Verified backend test baselines: **`137 passed`** across `15` test modules with local CMS Parquets present in Phase 22; **`103 passed, 34 dataset-dependent setup errors`** (`FileNotFoundError` for excluded CMS/AMA PTP Parquets, `0` assertion failures) when run solely from the isolated submission ZIP in Phase 25.2.)*

---

## 10. Licensing & Dataset Acquisition

- **Code License:** Original project source code and documentation are licensed under the **MIT License** — see [LICENSE](file:///d:/Workspace/Projects/EXL_HACKATHON/LICENSE) (`Copyright (c) 2026 HORIZON`).
- **Third-Party Data Exclusion:** The MIT License does **not** apply to CMS NCCI PTP/MUE datasets, AMA CPT® content, or CMS DE-SynPUF data. Local copies of processed PTP/MUE Parquets and raw archives are excluded from public distribution.
- **Fixture Review Hold:** `datasets/processed/test_fixtures/expected_edit_scenarios.json` is kept locally for review and excluded from public distribution pending a separate licensing decision.
- **Manual Acquisition from Official CMS Sources:**
  - **Full CMS NCCI PTP (`2026_Q4 v323r0`, `2027_Q1 v330r0`):** Requires individual browser acceptance of the **AMA CPT® End User Point and Click License Agreement** at `https://www.cms.gov/license/ama?file=...` before downloading into `datasets/ptp/{practitioner,hospital}/`.
  - **CMS NCCI MUE (`2026_Q4`, `2027_Q1`):** Obtain from official CMS current/archive MUE pages; review applicable redistribution terms separately before republishing.
  - **CMS DE-SynPUF Sample 1 (`2008–2010`):** Obtain from official CMS DE-SynPUF pages (excluded from repository/ZIP due to size, `~2.5 GB` extracted).
  - **Manifests & Checksums:** `datasets/manifests/` preserves source metadata and SHA-256 verification records. These datasets cannot all be redistributed or automatically regenerated without manual acquisition.
