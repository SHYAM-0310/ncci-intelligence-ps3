# Project Overview — **NCCI INTELLIGENCE**

**Hackathon:** EXL × IIT Madras Shaastra 2027 — Data & AI Hackathon  
**Problem Statement:** PS3 — High-Throughput Rules Engine  
**Brand Promise:** *Clarity in every claim. Precision in every rule.*

---

## 1. The Real-World Problem
Healthcare payers process millions of claim lines daily under **CMS National Correct Coding Initiative (NCCI)** rules:
- **Procedure-to-Procedure (PTP) edits** prevent improper unbundling of directed `(Column 1, Column 2)` code pairs, governed by modifier indicators (`0`, `1`, `9`).
- **Medically Unlikely Edits (MUE)** cap maximum units of service per line (`MAI 1`) or per date of service (`MAI 2` policy / `MAI 3` clinical).

CMS releases updated quarterly tables (e.g., `2026_Q4`, `2027_Q1`) containing **millions of edit rows**. Evaluating claims accurately requires strict **Date-of-Service (DOS)** quarter isolation, immutable provenance, safe rule updates without downtime, and high throughput—while business teams also need a safe way to author custom payment-integrity rules without corrupting official CMS data.

---

## 2. Proposed Solution
**NCCI INTELLIGENCE** is a local enterprise healthcare claims integrity platform combining:
1. **High-Throughput Official CMS Rules Engine:** Compact NumPy-backed PTP storage (`176.73 MB` across `9,020,318` rows), integer-keyed adjacency (`8.05M` edges), bounded quarter/MUE caching, and opt-in sparse batch mode—verified at **1,000,000 claim lines in `40.0963s` (`24,939.99 lps`)** and **`40.4136s` (`24,744.14 lps`)** in sparse CMS-only mode.
2. **Smart Rule Editor & Governance Stack:** Deterministic template-based plain-language parser (no LLM, no `eval`/`exec`, no arbitrary SQL), read-only duplicate/conflict validator, isolated before/after impact simulator, append-only SQLite versioning with immutability triggers, atomic overlay publication, and instant rollback.
3. **Explicit Opt-In Live Custom-Rule Adjudication:** `POST /api/v1/claims/process` and `/batch` evaluate **official CMS rules only by default** (`apply_custom_overlay: false`). When `apply_custom_overlay: true` is explicitly passed, the engine pins one CMS snapshot and one published custom overlay snapshot together and returns custom findings separately with locked `custom_user_authored` provenance.
4. **Light-First 8-Page React + TypeScript Platform:** Branded **NCCI INTELLIGENCE** interface featuring *The Lineage Fork* mark and the **Rule Lineage** visual grammar across `Intelligence Overview`, `Live Adjudication`, `Rule Studio`, `Impact Analysis`, `Rule Library`, `Validation Center`, `Release Management`, and `CMS Reference`.

---

## 3. Technology Stack
- **Backend (`Python 3.11.1`):** `fastapi==0.115.12`, `uvicorn==0.34.2`, `pydantic==2.11.3`, `numpy==1.26.4`, `pyarrow==23.0.1`, `pandas==3.0.5`, stdlib `sqlite3` (WAL mode + immutability triggers).
- **Testing:** `pytest==8.3.5`, `httpx==0.28.1` (`137 passed` across `15` test modules).
- **Frontend:** Node.js `v22.18.0`, React `18.3.1`, TypeScript `5.6.3`, Vite `5.4.21` (zero heavy UI framework dependencies).
