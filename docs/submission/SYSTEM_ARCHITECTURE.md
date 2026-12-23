# System Architecture — **NCCI INTELLIGENCE**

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

  subgraph CMS["Official CMS Engine (Strictly Read-Only)"]
    HR["RuleHotReloadManager (Atomic Bundle Swap)"]
    Pipe["ClaimProcessingPipeline (QuarterResolver → PTP → MUE → Explanations)"]
    Repo["RuleRepository (Compact NumPy + Int Adjacency · 9.02M PTP · 67.1K MUE)"]
  end

  subgraph Cust["Isolated Custom Rule Overlay Stack"]
    Store["CustomRuleStore (SQLite WAL + BEFORE UPDATE/DELETE Triggers)"]
    Parser["NLRuleParser (Deterministic Templates)"]
    Val["CustomRuleValidator (Read-Only Conflict Checks)"]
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

## 1. Frontend Architecture (`frontend/src/`)
- **8 Views:** `DashboardPage` (*Intelligence Overview*), `ClaimAdjudicationPage` (*Live Adjudication*), `RuleEditorPage` (*Rule Studio*), `SimulationPage` (*Impact Analysis*), `RuleLibraryPage` (*Rule Library*), `ValidationPage` (*Validation Center*), `PublishedRulesPage` (*Release Management*), `CmsReferencePage` (*CMS Reference*).
- **Reusable Brand & Data-Viz Components:** `BrandMark.tsx` (*The Lineage Fork* SVG), `BenchmarkChart.tsx` (pure SVG axis + `< 60s` SLA pass zone), `ComparisonChart.tsx` (Baseline vs. Proposed SVG), `LineageStepper.tsx`, `Layout.tsx`, `StatusBadge.tsx`, `ConfirmModal.tsx`, `Toast.tsx`, `Skeleton.tsx`.
- **API Integration:** Strict typed `apiClient.ts` calling Vite same-origin proxy (`/api`, `/health` → `127.0.0.1:8000`).

## 2. Official CMS Rules Engine (`backend/services/`)
- **`RuleRepository` (`rule_repository.py`):** Loads `4` full PTP Parquets (`9,020,318` rows) and `6` full MUE Parquets (`67,137` rows). Uses collision-free 40-bit packed keys, integer YYYYMMDD dates, preserved duplicate source rows, and pre-warmed integer-keyed PTP adjacency (`8.05M` edges).
- **`QuarterResolver` (`quarter_resolver.py`):** Strict DOS-based resolution (`2026_Q4`: `2026-10-01`..`2026-12-31`, `2027_Q1`: `2027-01-01`..`2027-03-31`) with bounded caching. Rejects `2008–2010` DOS in strict mode; simulation requires explicit `simulation_quarter`.
- **`PTPEvaluator` (`ptp_evaluator.py`):** Directed `(Column 1, Column 2)` evaluation; indicator `0` = conflict, `1` + NCCI modifier = `NEEDS_MODIFIER_VALIDATION`, `9` = not applicable.
- **`MUEEvaluator` (`mue_evaluator.py`):** Category-isolated (`practitioner` / `hospital` / `dme`); `MAI 1` line-level, `MAI 2`/`3` DOS claim-scoped `(beneficiary_id, provider_id, dos)`. Missing units/grouping emit explicit unresolved outcomes.
- **`ExplanationBuilder` (`explanation_builder.py`):** Emits rule ID, quarter, source filename, SHA-256 hash, modifier/MAI details, and rationale. Supports opt-in sparse mode (`include_non_violating=False`) to skip allocating non-violating explanations.
- **`RuleHotReloadManager` (`rule_hot_reload.py`):** Thread-safe single-reference swap with `pin_bundle()` context manager and `409 Conflict` guard for concurrent reloads.

## 3. Isolated Custom Rule Governance Stack
- **`CustomRuleStore` (`custom_rule_store.py`):** SQLite WAL store with `PRAGMA foreign_keys=ON`, parameterized SQL, and `BEFORE UPDATE` / `BEFORE DELETE` triggers enforcing append-only immutability on `custom_rule_versions` and `custom_rule_audit_log`.
- **`NLRuleParser` (`nl_rule_parser.py`):** Deterministic regex/template parser returning `PARSED`, `NEEDS_CLARIFICATION`, or `UNSUPPORTED`. Zero LLM calls, zero `eval`/`exec`, zero arbitrary SQL.
- **`CustomRuleValidator` (`custom_rule_validator.py`):** Read-only checks against official CMS tables and custom rules (duplicates, modifier/MAI clashes, reversed pairs, overlapping date spans, missing historical eras).
- **`CustomRuleSimulator` (`custom_rule_simulator.py`):** Runs identical bounded samples (`≤ 500` claims) against CMS baseline vs. temporary custom overlay.
- **`CustomRuleOverlayManager` (`custom_rule_overlay.py`):** Atomic immutable `CustomRuleOverlaySnapshot` (`_ptp_index`, `_mue_index`) with `pin_snapshot()`, `evaluate_claim()`, `publish()`, and non-destructive `rollback()` creating a new immutable snapshot.

## 4. Live Adjudication Provenance Separation
In `backend/app/routes/claims.py`:
- Default (`apply_custom_overlay=False`): CMS snapshot pinned only; zero custom evaluation.
- Opt-in (`apply_custom_overlay=True`): **One** CMS snapshot and **one** published custom overlay snapshot pinned together for the entire request/batch. Official CMS findings remain inside `ptp_report`, `mue_report`, and `explanation_report`; custom findings are returned separately inside `custom_findings` with `provenance: "custom_user_authored"`, `rule_key`, `version_id`, `payload_sha256`, `overlay_snapshot_id`, and `overlay_version`.
