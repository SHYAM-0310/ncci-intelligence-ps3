# **NCCI INTELLIGENCE**

*Clarity in every claim. Precision in every rule.*

**EXL × IIT Madras Shaastra 2027 — Data & AI Hackathon · Problem Statement 3 (PS3): High-Throughput Rules Engine**

NCCI INTELLIGENCE is a local enterprise healthcare claims-integrity platform combining a **high-throughput CMS NCCI PTP & MUE adjudication engine** (**1,000,000 claim lines in `40.0963s` / `40.4136s` sparse mode**) with a **governed Smart Rule Editor** and an **8-page light-first React + TypeScript interface**.

- Official CMS rules (**`9,020,318` PTP rows** + **`67,137` MUE rows** across `2026_Q4` and `2027_Q1`) remain **strictly read-only**.
- Live claim endpoints (`POST /api/v1/claims/process` and `/batch`) evaluate **CMS rules only by default** (`apply_custom_overlay: false`). Passing `apply_custom_overlay: true` evaluates the active published custom overlay snapshot as a separate additive pass with locked `custom_user_authored` provenance.

---

## Live Demo (Cloud)

| Component | URL | Notes |
|---|---|---|
| **Web Application (Vercel)** | https://ncci-intelligence-ps3.vercel.app | Open this link to view the app — it connects automatically to the backend below |
| **API & Swagger Docs (Render)** | https://ncci-intelligence-ps3.onrender.com/docs | Base API URL: `https://ncci-intelligence-ps3.onrender.com` |

> **Cloud Demo Scope:** The hosted free-tier deployment runs the full UI, API docs, and custom-rule drafting/parsing APIs. Because AMA CPT®-licensed CMS PTP/MUE Parquet files are excluded from GitHub (and loading all `9.02M` rows exceeds Render Free tier's 512 MB RAM), live CMS adjudication endpoints return `503` in the cloud deployment. Run locally with the licensed datasets for full CMS adjudication, simulation, hot-reload, and the `137/137` pytest suite. Render Free sleeps when idle, so the first request after inactivity may take ~30–60 seconds to wake up.

---

## Submission Guide (Quick Links)

| Document | Contents |
|---|---|
| [PROJECT_OVERVIEW.md](docs/submission/PROJECT_OVERVIEW.md) | Problem statement, proposed solution, capabilities, stack |
| [SYSTEM_ARCHITECTURE.md](docs/submission/SYSTEM_ARCHITECTURE.md) | Detailed component & provenance architecture |
| [PERFORMANCE_REPORT.md](docs/submission/PERFORMANCE_REPORT.md) | 1M sparse benchmarks, Phase 16 overlay benchmark, exclusions |
| [DEMO_RECOVERY_PLAN.md](docs/submission/DEMO_RECOVERY_PLAN.md) | Safe recovery steps for live demo issues |
| [KNOWN_LIMITATIONS.md](docs/submission/KNOWN_LIMITATIONS.md) | Honest data, security, and benchmark disclosures |
| [JUSTIFICATION.md](docs/submission/JUSTIFICATION.md) | Technical & design justification across 26 key decisions |
| [SUBMISSION_MANIFEST.md](docs/submission/SUBMISSION_MANIFEST.md) | Complete artifact inventory & verification summary |
| [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md) | Local startup, API health check, troubleshooting |

---

## Live Application Screenshots

All screenshots below are captured directly from the running application using **synthetic demonstration data only** (`DEMO-LIVE-001`, `Z1001`, `Z1002`, `Z9001`).

### Intelligence Overview
![Intelligence Overview](docs/assets/overview.png)

### Live Adjudication
![Live Adjudication](docs/assets/live_adjudication.png)

### Rule Studio (Split-Screen Authoring)
![Rule Studio](docs/assets/rule_studio.png)

### Validation Center (Conflict & Duplicate Checks)
![Validation Center](docs/assets/validation_center.png)

### Impact Analysis (Before / After Simulation)
![Impact Analysis](docs/assets/impact_analysis.png)

### Rule Library (Immutable Version Lineage)
![Rule Library](docs/assets/rule_library.png)

---

## 1. Problem Statement & Motivation

Healthcare payers process high volumes of claims against quarterly **CMS National Correct Coding Initiative (NCCI)** edit tables:
- **Procedure-to-Procedure (PTP)** edits prevent unbundling of directed `(Column 1, Column 2)` code pairs under modifier indicators `0`, `1`, and `9`.
- **Medically Unlikely Edits (MUE)** enforce maximum units per line (`MAI 1`) or per date of service (`MAI 2` policy / `MAI 3` clinical).

Teams need **fast, deterministic, quarter-isolated adjudication** with traceable explanations, **zero-downtime rule updates**, and a **governed way to author custom rules** without corrupting official CMS data.

---

## 2. Key Capabilities

- **Quarter-Aware CMS Rules Engine:**
  - Compact NumPy-backed PTP storage with collision-free 40-bit packed keys (`176.73 MB` across 4 full tables), lazy `PTPRule` materialization, and pre-warmed integer-keyed adjacency (`8.05M` edges).
  - Strict **Date-of-Service (DOS)** quarter resolution (`2026_Q4`: `2026-10-01`..`2026-12-31`, `2027_Q1`: `2027-01-01`..`2027-03-31`); rejects historical `2008–2010` DOS unless explicit `simulation_quarter` is supplied.
  - Ordered `(Column 1, Column 2)` PTP evaluation honoring modifier indicators `0` / `1` / `9` and `NEEDS_MODIFIER_VALIDATION`.
  - Category-isolated (`practitioner` / `hospital` / `dme`) MUE evaluation honoring `MAI 1`, `MAI 2`, and `MAI 3`, plus explicit unresolved outcomes for missing units or grouping identifiers.
  - Unified traceable explanations with source filenames and SHA-256 provenance, plus opt-in sparse batch mode (`include_non_violating=False`).
  - Zero-downtime atomic hot reload (`RuleHotReloadManager`) with pinned batch snapshots and `409 Conflict` guard for concurrent reloads.
- **FastAPI Layer:** `/health`, `/api/v1/claims/process`, `/api/v1/claims/batch`, `/api/v1/rules/*`, and 14 `/api/v1/custom-rules/*` endpoints with Pydantic v2 (`extra="forbid"`), path redaction, and conservative CORS.
- **Smart Rule Editor & Governance:**
  - Deterministic stdlib NL parser (`PARSED` / `NEEDS_CLARIFICATION` / `UNSUPPORTED`; no LLM, `eval`, `exec`, or arbitrary SQL).
  - Read-only duplicate & conflict validator against CMS and custom rules.
  - Bounded (`≤ 500` claims) before/after impact simulator, append-only SQLite WAL store with immutability triggers, atomic overlay publication, and non-destructive rollback.
- **Opt-In Live Custom-Rule Adjudication:** `apply_custom_overlay: false` by default; when `true`, pins one CMS snapshot and one published custom overlay snapshot together and returns custom findings separately with `custom_user_authored` provenance.
- **8-Page Light-First Platform:** `Intelligence Overview`, `Live Adjudication`, `Rule Studio`, `Impact Analysis`, `Rule Library`, `Validation Center`, `Release Management`, `CMS Reference`.

---

## 3. Architecture Diagram

```mermaid
flowchart LR
  subgraph UI["React + TypeScript Frontend (8 Pages · :3000)"]
    Nav["Overview · Live Adjudication · Rule Studio · Impact Analysis · Rule Library · Validation · Releases · CMS Reference"]
    Client["Typed apiClient.ts"]
  end

  subgraph API["FastAPI Backend (127.0.0.1:8000)"]
    Claims["POST /api/v1/claims/process & /batch"]
    Rules["GET /api/v1/rules/* · POST /reload"]
    Custom["/api/v1/custom-rules/* (14 endpoints)"]
  end

  subgraph CMS["Official CMS Engine (Read-Only)"]
    HR["RuleHotReloadManager (Atomic Bundle Swap)"]
    Pipe["ClaimProcessingPipeline (QuarterResolver → PTP → MUE → Explanations)"]
    Repo["RuleRepository (9.02M PTP · 67.1K MUE)"]
  end

  subgraph Cust["Isolated Custom Rule Overlay Stack"]
    Store["CustomRuleStore (SQLite WAL + Triggers)"]
    Parser["NLRuleParser (Deterministic Templates)"]
    Val["CustomRuleValidator (Read-Only)"]
    Sim["CustomRuleSimulator (Temp Overlay Diff)"]
    OM["CustomRuleOverlayManager (Atomic Immutable Snapshot)"]
  end

  Nav --> Client
  Client --> Claims
  Client --> Rules
  Client --> Custom

  Claims -->|"pin_bundle()"| HR --> Pipe --> Repo
  Claims -->|"if apply_custom_overlay=true: pin_snapshot()"| OM
  Rules --> HR
  Custom --> Parser
  Custom --> Store
  Custom --> Val
  Custom --> Sim
  Custom --> OM
  Val --> Repo
  Sim --> Pipe
  Sim --> Repo
```

---

## 4. Technology Stack

- **Backend (`Python 3.11.1`):** `pandas==3.0.5`, `pyarrow==23.0.1`, `numpy==1.26.4`, `fastapi==0.115.12`, `uvicorn==0.34.2`, `pydantic==2.11.3`, `pytest==8.3.5`, `httpx==0.28.1`, `openpyxl==3.1.5`, `requests==2.32.5`, `beautifulsoup4==4.13.4`, stdlib `sqlite3` (WAL mode).
- **Frontend:** Node.js `v22.18.0`, npm `10.9.3`, React `18.3.1`, TypeScript `5.6.3`, Vite `5.4.21`.

---

## 5. Verified Benchmark Results

Source reports: [phase_d_1m_sparse_run1.json](docs/benchmarks/phase_d_1m_sparse_run1.json) and [phase_d_1m_sparse_run2.json](docs/benchmarks/phase_d_1m_sparse_run2.json).
Hardware: Intel Core i7-12650H (10C/16T), `15.65 GB` RAM, Windows 11, Python `3.11.1`, seed `20270101` (`270,251` claims / `1,000,000` lines across `practitioner`/`hospital` and `2026_Q4`/`2027_Q1`).

| Metric | Run 1 (`PASS`) | Run 2 (`PASS`) |
|---|---:|---:|
| Mode | Sparse (`include_non_violating=False`) | Sparse (`include_non_violating=False`) |
| **Processing time (1M lines)** | **`40.0963s`** | **`40.4136s`** |
| **Throughput** | **`24,939.99 lines/sec`** | **`24,744.14 lines/sec`** |
| Target (`< 60.0s` / `≥ 16,666.67 lps`) | **`PASS`** (`19.90s` headroom) | **`PASS`** (`19.59s` headroom) |
| Cold load / Adj pre-warm / Gen *(excluded)* | `15.42s` / `2.09s` / `12.97s` | `15.55s` / `1.95s` / `12.23s` |
| Peak RSS | `3,089.50 MB` | `3,078.48 MB` |
| Emitted / Skipped explanations | `214,951` / `905,107` | `214,951` / `905,107` |
| Claim-ID SHA-256 parity | Exact match (`0` failed) | Exact match (`0` failed) |

**Focused Custom-Overlay HTTP Benchmark (Phase 16)** — `500` claims / `1,500` lines × `3` runs via `TestClient`:
- CMS-only (`apply_custom_overlay=False`): **`2.0184s`** avg (`247.7` claims/s, `743.2` lines/s, `0` failed)
- Empty overlay (`apply_custom_overlay=True`, 0 rules): **`2.1937s`** avg (`0` failed)
- Published PTP+MUE overlay (`1` PTP + `1` MUE): **`2.1520s`** avg (`525` custom findings, `0` failed)

> **Measured vs. projected:** The `< 60s` target is **measured and passed in opt-in sparse CMS-only engine mode**. Default **verbose** mode (`include_non_violating=True`) was **not** benchmarked at 1M lines; its 100K measurement (`7.01s`) projects to `~70.15s` at 1M. Cold rule load, adjacency warm-up, dataset generation, custom-overlay evaluation, and full JSON serialization of all `270,251` claims are excluded from the `40.10s` timer.

---

## 6. Installation & Setup

```powershell
# 1. Install exact Python dependencies
python -m pip install -r requirements.txt

# 2. Install frontend dependencies
Set-Location frontend; npm ci; Set-Location ..

# 3. Start FastAPI backend (isolated demo DB; ~15s CMS preload once local Parquets are present)
$env:EXL_CUSTOM_RULES_DB = "$PWD\tmp\demo_custom_rules.db"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 4. Start React + Vite frontend (http://127.0.0.1:3000)
Set-Location frontend; npm run dev -- --host 127.0.0.1
```

See [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md) for the complete local startup and walkthrough guide.

---

## 7. Dataset Summary & Acquisition Prerequisites

| Dataset | Status | Details |
|---|---|---|
| **CMS NCCI PTP** (`2026_Q4 v323r0` & `2027_Q1 v330r0`) | Local only | `16` full archives (+ `2` Q1 2027 change archives); **`9,020,318` rows** across 4 full Parquets + 2 audit deltas |
| **CMS NCCI MUE** (`2026_Q4` & `2027_Q1`) | Local only | `6` full tables (`67,137` rows) across `practitioner`, `hospital`, and `dme` |
| **CMS DE-SynPUF Sample 1** (`2008–2010`) | Local only | `4` archives (Carrier `1A`/`1B`, Outpatient, Inpatient) used as benchmark seed pools |
| **Historical NCCI (`2008–2010`)** | **Not available** | Not publicly published by CMS; strict mode rejects `2008–2010` DOS |

> **Data Privacy, Licensing & Local Full-Data Verification:**
> - **Zero real patient data (PHI):** Only official CMS reference rule tables and public synthetic DE-SynPUF / handcrafted demonstration records are used.
> - **Why raw/processed CMS datasets are excluded from this repository:** Full CMS NCCI PTP tables require individual click-through acceptance of the **AMA CPT® End User Point and Click License Agreement**, and processed CMS/AMA Parquets and DE-SynPUF archives (`~2.5 GB`) cannot be redistributed in a public repository.
> - **Full local verification passed:** Every single test case passes locally with all 10 full CMS rule tables loaded — **`137 passed, 0 failed`** across all `15` test modules (including all `34` `@pytest.mark.licensed_data` CMS accuracy, boundary, PTP, MUE, and end-to-end tests). In this public repository without the excluded licensed datasets, running `python -m pytest -m "not licensed_data" -q` passes **`103 passed, 34 deselected, 0 failed, 0 errors`**.

See [docs/](docs/) and [datasets/manifests/](datasets/manifests/) for provenance metadata and SHA-256 verification records.

---

## 8. Testing & Reproducibility

```powershell
# Backend regression suite
python -m pytest tests/ -q

# Frontend TypeScript check & production build
Set-Location frontend; npx tsc --noEmit; npm run build; Set-Location ..
```

- **Full licensed-data environment:** **`137 passed`** across `15` test modules (`exit 0`).
- **Default isolated ZIP run (`python -m pytest tests/ -q`, without licensed CMS/AMA Parquet fixtures):** **`103 passed, 34 setup errors`** (`FileNotFoundError` for excluded CMS/AMA PTP Parquets, `0` assertion failures); frontend `npm ci`, `npx tsc --noEmit`, and `vite build` all passed cleanly.
- **Recommended evaluator command (below, without licensed CMS/AMA Parquet fixtures):** **`103 passed, 34 deselected`**, **`0` failures, `0` errors** (`exit 0`).
- **Live 5-part browser E2E (Phase 18):** **5/5 passed** (`0` console/page/HTTP ≥ 400 errors; `1920×1080` & `1366×768`).

**Evaluator test command (public submission ZIP, without licensed CMS/AMA Parquet files):**

```powershell
python -m pytest -m "not licensed_data" -q
```

**Inspect which tests require local licensed CMS/AMA data:**

```powershell
python -m pytest -m licensed_data --collect-only -q
```

**Verified result:** `103 passed, 34 deselected`.
- Tests marked `@pytest.mark.licensed_data` (registered in `pytest.ini`) genuinely require locally acquired licensed CMS/AMA PTP/MUE Parquet files; they are **not** failed tests and no assertions were weakened.
- The full licensed-data development environment runs all **`137` tests** via `python -m pytest -q`.
- Evaluators must obtain any restricted datasets independently under their applicable licensing terms.

---

## 9. Known Limitations

1. **Opt-in custom overlay integration:** Live `/api/v1/claims/process` and `/batch` run CMS rules only by default (`apply_custom_overlay: false`). Custom rules fire only when `apply_custom_overlay: true` and published inside the active overlay snapshot.
2. **Localhost-only, no authentication/RBAC:** All API endpoints are unauthenticated; keep bound to `127.0.0.1`.
3. **Historical CMS data gap:** Official `2008–2010` CMS NCCI tables are unavailable; DE-SynPUF benchmarks use documented synthetic overrides for `DOS`, `units`, and `modifiers`.
4. **Verbose 1M unmeasured:** Only sparse CMS-only mode was measured at `1,000,000` lines; verbose mode is projected at `~70.15s`.
5. **SQLite & frontend tests:** Single-host SQLite is used for custom rules; frontend has TypeScript + Vite build + live E2E verification (no Vitest unit suite).

---

## 10. AI-Tool Use Disclosure

AI-assisted development tools (**ChatGPT**, **Claude Code**, and **Antigravity**) were used collectively for development assistance during this project.

**Runtime AI Distinction:**
- `NLRuleParser` is **deterministic and template-based** (Python stdlib regex/templates).
- `PTPEvaluator`, `MUEEvaluator`, and `QuarterResolver` implement **deterministic application logic**.
- **No generative AI or LLM runs at runtime** or makes authoritative CMS adjudication decisions.

---

## 11. License & Third-Party Data Notice

- **Code License:** Original project source code and documentation are licensed under the **MIT License** — see [LICENSE](LICENSE) (`Copyright (c) 2026 HORIZON`).
- **Third-Party Data Exclusion:** The MIT License does **not** apply to CMS NCCI PTP/MUE datasets, AMA CPT® content, or CMS DE-SynPUF data. Local copies of processed PTP/MUE Parquets and raw archives are excluded from public distribution.
- **Fixture Review Hold:** `datasets/processed/test_fixtures/expected_edit_scenarios.json` is kept locally for review and excluded from public distribution pending a separate licensing decision.
- **Manual Acquisition from Official CMS Sources:**
  - **Full CMS NCCI PTP (`2026_Q4 v323r0`, `2027_Q1 v330r0`):** Requires individual browser acceptance of the **AMA CPT® End User Point and Click License Agreement** at `https://www.cms.gov/license/ama?file=...` before downloading into `datasets/ptp/{practitioner,hospital}/`.
  - **CMS NCCI MUE (`2026_Q4`, `2027_Q1`):** Obtain from official CMS current/archive MUE pages; review applicable redistribution terms separately before republishing.
  - **CMS DE-SynPUF Sample 1 (`2008–2010`):** Obtain from official CMS DE-SynPUF pages (excluded from repository/ZIP due to size, `~2.5 GB` extracted).
  - **Manifests & Checksums:** `datasets/manifests/` preserves source metadata and SHA-256 verification records. These datasets cannot all be redistributed or automatically regenerated without manual acquisition.
