# Temporal Compatibility Analysis — DE-SynPUF (2008–2010) vs NCCI Rules (2026–2027)

## 1. The Temporal Gap

| Dataset | Verified Date Coverage | Notes |
|---|---|---|
| DE-SynPUF Carrier Sample 1A & 1B | `2008-01-01` to `2010-12-31` | Both `CLM_FROM_DT` and `CLM_THRU_DT` strictly inside 2008–2010; 0 nulls. |
| DE-SynPUF Outpatient Sample 1 | `2007-12-12` to `2010-12-31` | `CLM_THRU_DT` starts `2008-01-01`; `11,253` `SEGMENT=2` rows have null dates (278 have no matching `SEGMENT=1`). |
| DE-SynPUF Inpatient Sample 1 | `2007-11-27` to `2010-12-31` | `CLM_THRU_DT` starts `2008-01-01`; `68` `SEGMENT=2` rows inherit dates from `SEGMENT=1`. |
| **MUE Tables (Downloaded)** | **Q4 2026 (`2026-10-01`) & Q1 2027 (`2027-01-01`)** | 16–19 years **after** DE-SynPUF dates of service. |
| **PTP Quarterly Changes (Downloaded)** | **Q1 2027 (`2027-01-01`)** | Additions, deletions, and CCMI changes only. |
| **PTP Full Edit Tables (Pending Manual Download)** | **Q4 2026 (`2026-10-01`) & Q1 2027 (`2027-01-01`)** | Gated by AMA CPT® license agreement. |

---

## 2. Empirical Code Overlap (Despite the 17-Year Gap)

Measured directly against Q1 2027 MUE tables:
- **Carrier 1A (first 200,000 claims):** `3,191 / 4,285` unique HCPCS codes (**74.5%**) and **`317,157 / 373,054` lines (85.0%)** appear in Q1 2027 Practitioner MUE.
- **Outpatient Sample 1 (all 790,790 rows):** `4,624 / 5,618` unique HCPCS codes (**82.3%**) and **`3,468,995 / 3,774,339` lines (91.9%)** appear in Q1 2027 Outpatient Hospital MUE.

The remaining ~8–15% of claim lines use legacy/deleted/unlisted HCPCS codes (or confidential MUE codes omitted by CMS).

---

## 3. Rules-Engine Date-of-Service (DOS) & Rule-Version Semantics

When Phase 3 builds the rules engine, rule selection **must** follow these exact principles:

1. **Quarterly Rule Selection:** Map `claim_line.date_of_service` to its CMS calendar quarter:
   - Q1: `YYYY-01-01` .. `YYYY-03-31`
   - Q2: `YYYY-04-01` .. `YYYY-06-30`
   - Q3: `YYYY-07-01` .. `YYYY-09-30`
   - Q4: `YYYY-10-01` .. `YYYY-12-31`
2. **Effective & Deletion Date Boundaries (Inclusive/Exclusive):**
   - A rule version is active when `effective_date <= date_of_service` AND (`deletion_date IS NULL` OR `deletion_date == '*'` OR `date_of_service < deletion_date`).
   - Example verified from downloaded files: `0007M` is active on `2026-12-31` (Q4 2026 MUE = `1`) and inactive on `2027-01-01` (deleted effective Q1 2027).
3. **Rule Lookup Miss Behavior (No Silent Fallback!):**
   - If a 2008–2010 claim is passed to a engine holding **only** Q4 2026 / Q1 2027 rules in strict historical mode, the engine **must** return `NO_APPLICABLE_RULE_VERSION` — **never** silently apply Q1 2027 rules and claim historical compliance!

---

## 4. Recommended Dual Evaluation Modes for PS3

| Mode | Input Claims | Rule Version Applied | Valid Claim? |
|---|---|---|---|
| **Mode A — Strict Historical Accuracy Mode** | Fixtures / claims with `2026-10-01` – `2027-03-31` DOS (or manually added historical 2008–2010 rules) | Exact DOS-matched quarterly rule table | **Yes** — exact regulatory fidelity. |
| **Mode B — Throughput / Simulation Mode (Explicitly Labeled)** | DE-SynPUF Sample 1 (`4.74M` Carrier + `791K` Outpatient) | Explicitly configured `simulation_rule_version` (e.g., `"Q1_2027"`) | **Valid ONLY for performance benchmarking & mechanics testing**, NOT for claiming historical 2008–2010 improper-payment accuracy. Must emit `simulation_mode=true` and `applied_rule_quarter` on every result! |

---

## 5. Historical Rule Availability

- CMS maintains older MUE files on the [Medicare MUE Archive](https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edit-mue-archive). Older archived PTP quarterly files are also maintained by CMS behind the AMA CPT® license agreement.
- Note that even if 2008–2010 rule files are later downloaded, DE-SynPUF still lacks real CPT modifiers, units, and line-level DOS — so **Mode B (simulation)** and **CMS-grounded synthetic accuracy fixtures (`expected_edit_scenarios.json`)** remain essential for end-to-end PS3 verification.
