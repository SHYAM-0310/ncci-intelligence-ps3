# Performance Report — **NCCI INTELLIGENCE**

## 1. Environment
- **CPU:** Intel Core i7-12650H (10C / 16T)
- **RAM:** `15.65 GB`
- **OS:** Windows 11 (`Windows-10-10.0.26300-SP0`)
- **Python:** `3.11.1` (`numpy==1.26.4`, `pyarrow==23.0.1`, `fastapi==0.115.12`)
- **Rule Snapshot:** `cms_ncci_411c090e5cb1` (`9,020,318` PTP rows, `67,137` MUE rows, `8,048,718` adjacency edges across `2026_Q4` & `2027_Q1`)

---

## 2. Verified 1,000,000 Claim-Line Sparse Benchmark (CMS-Only Engine)
Source JSON artifacts (unmodified):
- `docs/benchmarks/phase_d_1m_sparse_run1.json`
- `docs/benchmarks/phase_d_1m_sparse_run2.json`

Workload: Deterministic seed `20270101` — **`270,251` claims / `1,000,000` claim lines** (`650,997` practitioner, `349,003` hospital; `451,622` in `2026_Q4`, `548,378` in `2027_Q1`).

| Metric | Run 1 (`PASS`) | Run 2 (`PASS`) |
|---|---:|---:|
| Mode | Sparse (`include_non_violating=False`) | Sparse (`include_non_violating=False`) |
| **Processing time (1M lines)** | **`40.0963s`** | **`40.4136s`** |
| **Throughput** | **`24,939.99 lines/sec`** | **`24,744.14 lines/sec`** |
| Claims / sec | `6,740.06` | `6,687.13` |
| Target (`< 60.0s` / `≥ 16,666.67 lps`) | **`PASS`** (`19.90s` headroom) | **`PASS`** (`19.59s` headroom) |
| Peak RSS | `3,089.50 MB` | `3,078.48 MB` |
| RSS growth during processing | `664.11 MB` | `664.41 MB` |
| Emitted / Skipped explanations | `214,951` / `905,107` | `214,951` / `905,107` |
| Failed claims / Missing SHA-256 | `0` / `0` | `0` / `0` |
| Input/Output claim-ID SHA-256 | `9457e3e9...ea031a` (exact match) | `9457e3e9...ea031a` (exact match) |

### Separately Timed (Excluded from `40.10s` Processing Timer)
| Step | Run 1 | Run 2 |
|---|---:|---:|
| Rule cold load | `15.4171s` | `15.5530s` |
| Adjacency pre-warm | `2.0864s` | `1.9530s` |
| Dataset generation | `12.9727s` | `12.2313s` |
| 200-claim serialization sample | `0.0675s` (`797,056 B`) | `0.0823s` (`797,024 B`) |
| Total wall elapsed | `72.6515s` | `71.8701s` |

---

## 3. Focused Custom-Overlay HTTP Benchmark (Phase 16)
Workload: `500` deterministic claims × `3` lines = `1,500` claim lines per batch, `3` repetitions per config via FastAPI `TestClient` (includes HTTP + JSON + Pydantic validation + `tracemalloc`, mock CMS repo, isolated temp SQLite DB).

| Configuration | Avg Time (s) | Runs (s) | Claims/s | Lines/s | Peak Python (MB) | Custom Findings | Failed |
|---|---:|---|---:|---:|---:|---:|---:|
| **A. CMS-only** (`apply_custom_overlay=False`) | `2.0184` | `2.0589, 1.9214, 2.0749` | `247.7` | `743.2` | `28.01` | `0` | `0` |
| **B. Empty overlay** (`apply_custom_overlay=True`, 0 rules) | `2.1937` | `2.2504, 2.1082, 2.2226` | `227.9` | `683.8` | `28.57` | `0` | `0` |
| **C. Small published overlay** (1 PTP + 1 MUE) | `2.1520` | `2.1005, 2.0530, 2.3026` | `232.3` | `697.0` | `29.86` | `525` | `0` |

---

## 4. Honest Measurement Caveats
1. **1M benchmark scope:** Measured **CMS-only sparse engine processing**. It does **not** include custom-rule overlays or full JSON serialization of all `270,251` claims.
2. **Verbose mode (`include_non_violating=True`):** **Projected** at `~70.15s` from the 100K benchmark (`7.01s`, `14,255.63 lines/sec`); **not measured at 1,000,000 lines**.
3. **DE-SynPUF synthetic overrides:** Beneficiary/provider/procedure pools come from DE-SynPUF Sample 1; `2026_Q4`/`2027_Q1` DOS, units, modifiers, and injected CMS conflict scenarios are explicitly synthetic for throughput testing.
