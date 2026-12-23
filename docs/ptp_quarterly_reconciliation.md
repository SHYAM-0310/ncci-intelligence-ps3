# PTP Quarterly Reconciliation Report (Q4 2026 → Q1 2027)

Machine-readable report: `ptp_reconciliation_report.json` *(local artifact `datasets/processed/rules/ptp_reconciliation_report.json`, excluded from public repository)*

**Reconciliation Status:** **`RECONCILED`** (`16 / 16` full PTP archives present; zero unexplained discrepancies across `9,020,318` total edit rows).

---

## 1. Exact Full Pair-Level Reconciliation Summary

| Category | Active Pairs Added (`Q4 → Q1`) | CMS Additions Matched | Extra Unexplained Adds | Active Pairs Removed (`Q4 → Q1`) | CMS Deletions Inactive in Q1 | Still Active in Q1 | CCMI Transitions Verified | Result |
|---|---|---|---|---|---|---|---|---|
| **Practitioner (`v323r0 → v330r0`)** | 4,192 | **4,192 / 4,192** | **0** | 9,066 | **9,066 / 9,066** | **0** | **19 / 19** | **RECONCILED** |
| **Hospital Outpatient (`v323r0 → v330r0`)** | 3,034 | **3,034 / 3,034** | **0** | 8,500 | **8,500 / 8,500** | **0** | **19 / 19** | **RECONCILED** |

---

## 2. Sample Verified CCMI Modifier-Indicator Transitions

| Column 1 | Column 2 | Q4 2026 (`v323r0`) Modifier | Q1 2027 (`v330r0`) Modifier | CMS Delta File Modifier | Verified? |
|---|---|---|---|---|---|
| `33274` | `33227` | `0` | `1` | `1` | `True` |
| `33274` | `33228` | `0` | `1` | `1` | `True` |
| `33274` | `33229` | `0` | `1` | `1` | `True` |

*(All 19 Practitioner and 19 Hospital Outpatient CCMI transitions are recorded individually in `ptp_reconciliation_report.json` *(local artifact `datasets/processed/rules/ptp_reconciliation_report.json`, excluded from public repository)*.)*

---

## 3. Verification Note on Delta Artifacts

The official Q1 2027 quarterly change files (`*_quarterly_changes.parquet`) are preserved solely as **audit artifacts** and were **never** blindly appended to the full PTP tables. All full-table Parquets come directly from CMS's complete 4-part `v323r0` and `v330r0` releases.
