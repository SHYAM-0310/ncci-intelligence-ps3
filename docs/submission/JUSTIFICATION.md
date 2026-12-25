<<<<<<<< HEAD:docs/submission/JUSTIFICATION.md
# Technical & Design Justification — **NCCI INTELLIGENCE**

*Concise engineering and domain rationale covering 26 key architecture, accuracy, performance, data-licensing, and governance decisions. Note: all `137/137` test cases pass locally with the full CMS datasets loaded; raw/processed AMA-licensed CMS files are excluded from this public repository for licensing compliance (zero PHI / zero real patient data).*
========
# Justification of **NCCI INTELLIGENCE**
>>>>>>>> 0ccd6ca241fadb37d4142c38aab03492d8f66f11:docs/submission/Justification_NCCI.md

### CMS NCCI Domain & Correctness
1. **How do you guarantee quarterly correctness?**  
   Each quarter (`2026_Q4`, `2027_Q1`) is loaded into an isolated namespace inside `RuleRepository` with its own metadata, SHA-256 checksum, and release window. Lookups require an explicit quarter key.
2. **Why use Date of Service (DOS) instead of processing date?**  
   CMS NCCI edits apply based on when the service was rendered, not when a batch runs. `QuarterResolver` resolves strictly from DOS and rejects unsupported dates.
3. **How are PTP pairs evaluated directionally?**  
   `(Column 1, Column 2)` is ordered—never sorted alphabetically or reversed. Reversed claim-line order still matches the directed rule `Column 1 → Column 2` regardless of line numbering.
4. **How do modifier indicators `0`, `1`, and `9` affect adjudication?**  
   `0` flags a conflict with no modifier bypass; `1` checks for NCCI-associated modifiers and flags `NEEDS_MODIFIER_VALIDATION` (never auto-assuming clinical validity); `9` marks the edit not applicable.
5. **How do you handle MUE `MAI 1`, `2`, and `3`?**  
   `MAI 1` evaluates each claim line independently; `MAI 2` (policy) and `MAI 3` (clinical) aggregate eligible units across lines sharing `(beneficiary_id, provider_id, dos, procedure_code)` within the claim.
6. **What happens when required claim data is missing (e.g., units or grouping IDs)?**  
   The engine never fabricates values. Missing units emit `MISSING_UNITS`; missing `beneficiary_id` or `provider_id` on `MAI 2/3` emits `MISSING_GROUPING_INFO`.
7. **Why are exact duplicate PTP rows preserved?**  
   Each full CMS PTP table contains 1 exact native duplicate source row. We preserve it for audit fidelity rather than silently dropping official CMS records.
8. **What happens with `2008–2010` historical DE-SynPUF dates?**  
   Official `2008–2010` CMS NCCI tables are not publicly available. Strict mode rejects those dates with an explanation; testing requires an explicit `simulation_quarter` labeled `SIMULATION`.

### Architecture & Hot Reload
9. **How do you prevent custom rules from modifying official CMS rules?**  
   Official CMS tables are read-only NumPy/Arrow structures in `RuleRepository`. Custom rules live in a separate SQLite database (`CustomRuleStore`) and immutable `CustomRuleOverlaySnapshot` with locked `provenance: "custom_user_authored"`.
10. **How does zero-downtime hot reload avoid interrupting active claims?**  
    `RuleHotReloadManager` loads and validates the full candidate snapshot before performing an atomic single-reference swap. Active requests/batches pin their snapshot via `pin_bundle()` for their full lifetime.
11. **What if a rule reload fails or two reloads run concurrently?**  
    Failed/incomplete loads preserve the previous active snapshot and log the failure. Concurrent reloads are rejected immediately with HTTP `409 Conflict`.
12. **How do you ensure batch consistency during custom-rule publication or rollback?**  
    When `apply_custom_overlay=true` on `/api/v1/claims/batch`, the endpoint pins **one** CMS bundle and **one** custom overlay snapshot outside the claim loop.
13. **Why does the Live Adjudication page default to CMS Only?**  
    To guarantee backward compatibility and strict regulatory transparency: `apply_custom_overlay` defaults to `false` on both the API and UI.

### Performance & Benchmarks
14. **How did you achieve 1,000,000 lines in ~40.1 seconds?**  
    Four targeted optimizations: (1) compact NumPy PTP storage with 40-bit packed keys (`176.73 MB`), (2) integer-keyed PTP adjacency (`8.05M` edges), (3) bounded `QuarterResolver` & `MUEEvaluator` table caching, and (4) opt-in sparse explanation mode (`include_non_violating=False`).
15. **How was the 1M-line benchmark measured?**  
    Using a monotonic high-resolution timer on `270,251` claims / `1,000,000` lines (seed `20270101`), repeated twice (`40.0963s`, `40.4136s`) with exact SHA-256 input/output claim-ID parity and `0` failed claims.
16. **Does the 1M benchmark include custom-rule overlays?**  
    **No.** It measured the CMS-only sparse engine path. Custom-overlay HTTP overhead was benchmarked separately on `500` claims / `1,500` lines × `3` runs (`2.0184s` CMS-only vs. `2.1520s` with published PTP+MUE overlay).
17. **Does the 1M benchmark include full JSON serialization and cold loading?**  
    **No.** Cold load (`~15.5s`), adjacency pre-warm (`~2.0s`), dataset generation (`~12.5s`), and a 200-claim serialization sample (`0.0675s`) are timed separately and reported honestly.
18. **What about verbose mode at 1M lines?**  
    Verbose mode (`include_non_violating=True`) was measured at `100K` (`7.01s`), projecting `~70.15s` at `1M`. It was **not** measured at `1M`.

### Smart Rule Editor, Governance & Security
19. **Does the natural-language parser use an LLM?**  
    **No.** `NLRuleParser` is 100% deterministic template/regex parsing using Python stdlib—zero external API calls, zero hallucination risk, zero `eval`/`exec`.
20. **How are ambiguous instructions handled?**  
    Missing or unclear values return `NEEDS_CLARIFICATION` with explicit `missing_fields` and `ambiguities`. Unsupported patterns return `UNSUPPORTED`. Parsing never auto-saves.
21. **How is a published custom rule version uniquely identified?**  
    Each immutable version stores a unique `version_id`, `rule_key`, `parent_version_id`, UTC timestamp, and canonical JSON `payload_sha256`. Overlay snapshots carry their own `snapshot_id` and `content_sha256`.
22. **How do you prevent a rolled-back rule from firing?**  
    `rollback()` atomically swaps `_active_snapshot` to a **new** immutable `ROLLED_BACK` snapshot restoring the target's rule set. Previous snapshots remain in history for auditability, and subsequent requests immediately read the new active snapshot.
23. **How do SQLite triggers protect audit integrity?**  
    `BEFORE UPDATE` and `BEFORE DELETE` triggers on `custom_rule_versions` and `custom_rule_audit_log` reject mutation or deletion of historical records.
24. **Is the API safe from arbitrary code execution or SQL injection?**  
    Yes: no `eval`/`exec` anywhere in `backend/`, parameterized SQL exclusively, Pydantic v2 `extra="forbid"`, and error-path redaction.
25. **Why is authentication not enabled?**  
    This is a single-user local hackathon prototype bound strictly to `127.0.0.1` with conservative CORS (`localhost:3000` / `127.0.0.1:3000`).
26. **What would be required for production deployment?**  
    OAuth2/JWT + RBAC (separating author/approver/publisher roles), TLS termination, PostgreSQL replacing SQLite for multi-node governance, distributed batch workers, measured 1M verbose/overlay benchmarks, and CI/CD with Playwright/Vitest.
