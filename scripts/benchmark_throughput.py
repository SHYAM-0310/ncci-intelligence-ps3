"""Reproducible throughput & memory benchmark for EXL PS3 High-Throughput Rules Engine.

Phase B benchmark script (does NOT modify any production code or raw/processed datasets).

Data provenance:
- Rule tables: Actual official CMS NCCI PTP (4 full tables, 9,020,318 rows) and
  MUE (6 full tables, 67,137 rows) for 2026_Q4 and 2027_Q1.
- Benchmark claims: Built deterministically from DE-SynPUF Sample 1 normalized/enriched
  claim-line seeds (`carrier_1a_sample_synthetic_enriched.parquet` and
  `outpatient_1_sample_synthetic_enriched.parquet`) with EXPLICITLY SYNTHETIC:
    * Supported-quarter Date of Service remapping (2026_Q4 / 2027_Q1)
    * Deterministic unit overrides for MUE threshold coverage
    * Sampled real CMS PTP pairs & modifier '59'/'XS' for realistic edit density
  These benchmark claims are NOT claimed to be real modern CMS claims.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import json
import platform
import random
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.models.claim_schema import CanonicalClaimLine
from backend.services.rule_hot_reload import RuleHotReloadManager
from backend.services.rule_repository import RuleRepository

CARRIER_SEED_PATH = (
    PROJECT_ROOT / "datasets/processed/synthetic_enrichment/carrier_1a_sample_synthetic_enriched.parquet"
)
OUTPATIENT_SEED_PATH = (
    PROJECT_ROOT / "datasets/processed/synthetic_enrichment/outpatient_1_sample_synthetic_enriched.parquet"
)

# Deterministic supported DOS values across 2026_Q4 and 2027_Q1
Q4_DATES = ("2026-10-05", "2026-10-20", "2026-11-12", "2026-11-28", "2026-12-10", "2026-12-29")
Q1_DATES = ("2027-01-04", "2027-01-18", "2027-02-09", "2027-02-24", "2027-03-08", "2027-03-26")

# Real modifiers used only for deterministic synthetic benchmark variety
SYNTH_MODIFIERS = (None, None, None, None, "59", "XS", "LT", "RT")


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.wintypes.DWORD),
        ("PageFaultCount", ctypes.wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_memory_mb() -> dict[str, float]:
    """Return current & peak RSS in MB using Windows PSAPI (stdlib ctypes, zero deps)."""
    if platform.system() != "Windows":
        return {"current_rss_mb": 0.0, "peak_rss_mb": 0.0}
    pmc = _PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    psapi = ctypes.windll.psapi
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
        ctypes.wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = ctypes.wintypes.BOOL
    handle = k32.GetCurrentProcess()
    ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb)
    if not ok:
        return {"current_rss_mb": 0.0, "peak_rss_mb": 0.0}
    return {
        "current_rss_mb": round(pmc.WorkingSetSize / (1024 * 1024), 2),
        "peak_rss_mb": round(pmc.PeakWorkingSetSize / (1024 * 1024), 2),
    }


def _sample_real_ptp_pairs(repo: RuleRepository, quarter: str, category: str, limit: int = 200) -> list[tuple[str, str, str]]:
    """Sample real active PTP pairs (col1, col2, mod_ind) deterministically from compact arrays."""
    from backend.services.rule_repository import (
        CODE_ID_BITS,
        CODE_ID_MASK,
        DEL_ACTIVE_SENTINEL,
    )

    tbl = repo._get_ptp_table(quarter, category)
    sk = tbl.sorted_keys
    del_arr = tbl.del_dates
    mod_arr = tbl.mod_indicators
    id_to_code = tbl.id_to_code
    n = int(sk.shape[0])
    step = max(1, n // (limit * 4))
    pairs: list[tuple[str, str, str]] = []
    for idx in range(0, n, step):
        if int(del_arr[idx]) != DEL_ACTIVE_SENTINEL:
            continue
        mi = int(mod_arr[idx])
        if mi == 9:
            continue
        key = int(sk[idx])
        c1 = id_to_code[key >> CODE_ID_BITS]
        c2 = id_to_code[key & CODE_ID_MASK]
        pairs.append((c1, c2, str(mi)))
        if len(pairs) >= limit:
            break
    return pairs


def _sample_real_mue_codes(
    repo: RuleRepository, quarter: str, category: str, limit_per_mai: int = 100
) -> dict[int, list[tuple[str, int]]]:
    """Sample real MUE (code, mue_value) buckets keyed by MAI 1, 2, 3."""
    mue_map = repo._get_mue_table(quarter, category)
    buckets: dict[int, list[tuple[str, int]]] = {1: [], 2: [], 3: []}
    for code, rule in mue_map.items():
        if rule.mai_code in buckets and len(buckets[rule.mai_code]) < limit_per_mai and rule.mue_value >= 1:
            buckets[rule.mai_code].append((code, rule.mue_value))
        if all(len(v) >= limit_per_mai for v in buckets.values()):
            break
    return buckets


def _load_seed_codes(path: Path, max_rows: int = 50000) -> tuple[list[str], list[str], list[str]]:
    """Read real DE-SynPUF beneficiary, provider, and HCPCS procedure code pools."""
    table = pq.read_table(path, columns=["beneficiary_id", "provider_id", "procedure_code"]).slice(0, max_rows)
    benes = [str(v) for v in table.column("beneficiary_id").to_pylist() if v]
    provs = [str(v) for v in table.column("provider_id").to_pylist() if v]
    codes = [str(v).strip().upper() for v in table.column("procedure_code").to_pylist() if v]
    # Deduplicate preserving deterministic order, keep bounded pool for fast synthesis
    uniq_benes = list(dict.fromkeys(benes))[:5000]
    uniq_provs = list(dict.fromkeys(provs))[:2000]
    return uniq_benes, uniq_provs, codes[:50000]


def generate_benchmark_claims(
    repo: RuleRepository,
    *,
    target_lines: int,
    seed: int,
    practitioner_ratio: float = 0.65,
) -> tuple[list[tuple[str, list[CanonicalClaimLine]]], dict[str, Any]]:
    """Generate deterministic benchmark claims totaling EXACTLY target_lines lines.

    Mix of claim scenarios:
      - ~70% clean / real DE-SynPUF code-pool claims (some multi-line)
      - ~15% claims containing a real active CMS PTP pair (mod 0 or mod 1)
      - ~15% claims containing real CMS MUE codes (MAI 1, 2, or 3, half exceeding limit)
    """
    rng = random.Random(seed)
    c_benes, c_provs, c_codes = _load_seed_codes(CARRIER_SEED_PATH)
    o_benes, o_provs, o_codes = _load_seed_codes(OUTPATIENT_SEED_PATH)

    ptp_pools = {
        ("2026_Q4", "practitioner"): _sample_real_ptp_pairs(repo, "2026_Q4", "practitioner"),
        ("2027_Q1", "practitioner"): _sample_real_ptp_pairs(repo, "2027_Q1", "practitioner"),
        ("2026_Q4", "hospital"): _sample_real_ptp_pairs(repo, "2026_Q4", "hospital"),
        ("2027_Q1", "hospital"): _sample_real_ptp_pairs(repo, "2027_Q1", "hospital"),
    }
    mue_pools = {
        ("2026_Q4", "practitioner"): _sample_real_mue_codes(repo, "2026_Q4", "practitioner"),
        ("2027_Q1", "practitioner"): _sample_real_mue_codes(repo, "2027_Q1", "practitioner"),
        ("2026_Q4", "hospital"): _sample_real_mue_codes(repo, "2026_Q4", "hospital"),
        ("2027_Q1", "hospital"): _sample_real_mue_codes(repo, "2027_Q1", "hospital"),
    }

    claims: list[tuple[str, list[CanonicalClaimLine]]] = []
    cat_counts: Counter[str] = Counter()
    q_counts: Counter[str] = Counter()
    size_hist: Counter[int] = Counter()
    scenario_counts: Counter[str] = Counter()

    lines_generated = 0
    claim_idx = 0
    size_choices = (1, 2, 2, 3, 3, 3, 4, 5, 6, 8)
    synth_fields_tag = ["date_of_service", "units", "modifier_1"]
    synth_method = f"desynpuf_seed_plus_cms_benchmark_v1:seed={seed}"

    while lines_generated < target_lines:
        claim_idx += 1
        remaining = target_lines - lines_generated
        desired_size = rng.choice(size_choices)
        n_lines = min(remaining, desired_size)

        is_prac = rng.random() < practitioner_ratio
        category = "practitioner" if is_prac else "hospital"
        claim_type = "carrier" if is_prac else "outpatient"
        source_ds = "carrier_1a_sample_seed" if is_prac else "outpatient_1_sample_seed"
        benes, provs, code_pool = (c_benes, c_provs, c_codes) if is_prac else (o_benes, o_provs, o_codes)

        is_q4 = rng.random() < 0.45
        quarter = "2026_Q4" if is_q4 else "2027_Q1"
        dos = rng.choice(Q4_DATES if is_q4 else Q1_DATES)
        cid = f"BM-{claim_idx:07d}"
        bene = rng.choice(benes)
        prov = rng.choice(provs)

        roll = rng.random()
        claim_lines: list[CanonicalClaimLine] = []

        if n_lines >= 2 and roll < 0.15:
            scenario_counts["ptp_injected"] += 1
            c1, c2, _mi = rng.choice(ptp_pools[(quarter, category)])
            codes_for_claim = [c1, c2] + [rng.choice(code_pool) for _ in range(n_lines - 2)]
            for li, code in enumerate(codes_for_claim, start=1):
                mod1 = rng.choice(SYNTH_MODIFIERS) if li == 2 else None
                claim_lines.append(
                    CanonicalClaimLine(
                        claim_id=cid,
                        claim_line_id=f"{cid}-L{li:02d}",
                        beneficiary_id=bene,
                        provider_id=prov,
                        date_of_service=dos,
                        procedure_code=code,
                        claim_type=claim_type,
                        source_dataset=source_ds,
                        modifier_1=mod1,
                        units=1,
                        is_synthetic_field=True,
                        synthetic_fields=synth_fields_tag,
                        synthetic_generation_method=synth_method,
                    )
                )
        elif roll < 0.30:
            scenario_counts["mue_injected"] += 1
            mai_pick = rng.choice((1, 2, 3))
            bucket = mue_pools[(quarter, category)][mai_pick]
            mcode, mlimit = rng.choice(bucket)
            exceed = rng.random() < 0.50
            if mai_pick in (2, 3) and n_lines >= 2:
                # Split across 2 lines to exercise DOS aggregation
                u_total = (mlimit + 1) if exceed else max(1, mlimit)
                u1 = max(1, u_total // 2)
                u2 = u_total - u1
                claim_lines.append(
                    CanonicalClaimLine(
                        claim_id=cid, claim_line_id=f"{cid}-L01", beneficiary_id=bene, provider_id=prov,
                        date_of_service=dos, procedure_code=mcode, claim_type=claim_type, source_dataset=source_ds,
                        units=u1, is_synthetic_field=True, synthetic_fields=synth_fields_tag,
                        synthetic_generation_method=synth_method,
                    )
                )
                claim_lines.append(
                    CanonicalClaimLine(
                        claim_id=cid, claim_line_id=f"{cid}-L02", beneficiary_id=bene, provider_id=prov,
                        date_of_service=dos, procedure_code=mcode, claim_type=claim_type, source_dataset=source_ds,
                        units=u2, is_synthetic_field=True, synthetic_fields=synth_fields_tag,
                        synthetic_generation_method=synth_method,
                    )
                )
                for li in range(3, n_lines + 1):
                    claim_lines.append(
                        CanonicalClaimLine(
                            claim_id=cid, claim_line_id=f"{cid}-L{li:02d}", beneficiary_id=bene, provider_id=prov,
                            date_of_service=dos, procedure_code=rng.choice(code_pool), claim_type=claim_type,
                            source_dataset=source_ds, units=1, is_synthetic_field=True,
                            synthetic_fields=synth_fields_tag, synthetic_generation_method=synth_method,
                        )
                    )
            else:
                units_val = (mlimit + 1) if exceed else max(1, mlimit)
                claim_lines.append(
                    CanonicalClaimLine(
                        claim_id=cid, claim_line_id=f"{cid}-L01", beneficiary_id=bene, provider_id=prov,
                        date_of_service=dos, procedure_code=mcode, claim_type=claim_type, source_dataset=source_ds,
                        units=units_val, is_synthetic_field=True, synthetic_fields=synth_fields_tag,
                        synthetic_generation_method=synth_method,
                    )
                )
                for li in range(2, n_lines + 1):
                    claim_lines.append(
                        CanonicalClaimLine(
                            claim_id=cid, claim_line_id=f"{cid}-L{li:02d}", beneficiary_id=bene, provider_id=prov,
                            date_of_service=dos, procedure_code=rng.choice(code_pool), claim_type=claim_type,
                            source_dataset=source_ds, units=1, is_synthetic_field=True,
                            synthetic_fields=synth_fields_tag, synthetic_generation_method=synth_method,
                        )
                    )
        else:
            scenario_counts["clean_desynpuf_seed"] += 1
            for li in range(1, n_lines + 1):
                claim_lines.append(
                    CanonicalClaimLine(
                        claim_id=cid, claim_line_id=f"{cid}-L{li:02d}", beneficiary_id=bene, provider_id=prov,
                        date_of_service=dos, procedure_code=rng.choice(code_pool), claim_type=claim_type,
                        source_dataset=source_ds, units=1, is_synthetic_field=True,
                        synthetic_fields=synth_fields_tag, synthetic_generation_method=synth_method,
                    )
                )

        claims.append((category, claim_lines))
        cat_counts[category] += n_lines
        q_counts[quarter] += n_lines
        size_hist[n_lines] += 1
        lines_generated += n_lines

    stats = {
        "seed": seed,
        "total_claims": len(claims),
        "total_lines": lines_generated,
        "lines_by_category": dict(cat_counts),
        "lines_by_quarter": dict(q_counts),
        "claims_by_scenario": dict(scenario_counts),
        "claim_size_histogram": {str(k): v for k, v in sorted(size_hist.items())},
        "source_seeds": [CARRIER_SEED_PATH.name, OUTPATIENT_SEED_PATH.name],
        "synthetic_overrides_note": (
            "DE-SynPUF Sample 1 provides beneficiary_id, provider_id, and HCPCS procedure-code pools. "
            "DOS values (2026_Q4/2027_Q1), units, modifiers, and injected real CMS PTP/MUE scenarios "
            "are explicitly synthetic for throughput benchmarking only."
        ),
    }
    return claims, stats


def run_baseline_benchmark(
    claims: list[tuple[str, list[CanonicalClaimLine]]],
    manager: RuleHotReloadManager,
    *,
    serialize_sample: int = 200,
    include_non_violating: bool = True,
) -> dict[str, Any]:
    """Run Stage 6 ClaimProcessingPipeline via pinned Stage 7 runtime bundle."""
    prac_claims = [lines for cat, lines in claims if cat == "practitioner"]
    hosp_claims = [lines for cat, lines in claims if cat == "hospital"]

    # Warm up PTPEvaluator adjacency caches separately so warm-up vs steady-state is visible
    with manager.pin_bundle() as bundle:
        t_warm0 = time.perf_counter()
        if prac_claims:
            bundle.pipeline.process_claim(prac_claims[0], "practitioner", include_non_violating=include_non_violating)
        if hosp_claims:
            bundle.pipeline.process_claim(hosp_claims[0], "hospital", include_non_violating=include_non_violating)
        warmup_s = time.perf_counter() - t_warm0
        mem_after_warmup = get_memory_mb()

        t_proc0 = time.perf_counter()
        prac_batch = (
            bundle.pipeline.process_batch(prac_claims, "practitioner", include_non_violating=include_non_violating)
            if prac_claims
            else None
        )
        hosp_batch = (
            bundle.pipeline.process_batch(hosp_claims, "hospital", include_non_violating=include_non_violating)
            if hosp_claims
            else None
        )
        proc_s = time.perf_counter() - t_proc0
        mem_after_proc = get_memory_mb()

    total_lines = (prac_batch.total_input_lines if prac_batch else 0) + (
        hosp_batch.total_input_lines if hosp_batch else 0
    )
    total_claims = (prac_batch.total_claims if prac_batch else 0) + (
        hosp_batch.total_claims if hosp_batch else 0
    )

    # Aggregate edit counts for exact parity checks against future optimizations
    edit_counts: Counter[str] = Counter()
    emitted_explanations = 0
    sample_for_ser = []
    for batch in (prac_batch, hosp_batch):
        if batch is None:
            continue
        for r in batch.results:
            edit_counts[f"status:{r.processing_status}"] += 1
            for k, v in r.summary_counts.items():
                edit_counts[k] += v
            if r.explanation_report is not None:
                emitted_explanations += len(r.explanation_report.explanations)
            if len(sample_for_ser) < serialize_sample:
                sample_for_ser.append(r)

    t_ser0 = time.perf_counter()
    ser_bytes = sum(len(json.dumps(r.to_dict())) for r in sample_for_ser)
    ser_s = time.perf_counter() - t_ser0

    return {
        "mode": "verbose_stage6_pipeline" if include_non_violating else "sparse_stage6_pipeline",
        "include_non_violating": include_non_violating,
        "emitted_explanation_objects": emitted_explanations,
        "total_claims": total_claims,
        "total_lines": total_lines,
        "warmup_seconds": round(warmup_s, 4),
        "processing_seconds": round(proc_s, 4),
        "lines_per_second": round(total_lines / proc_s, 2) if proc_s > 0 else 0.0,
        "claims_per_second": round(total_claims / proc_s, 2) if proc_s > 0 else 0.0,
        "estimated_1m_seconds": round(1_000_000 / (total_lines / proc_s), 2) if total_lines > 0 and proc_s > 0 else 0.0,
        "target_60s_met": (total_lines >= 1_000_000 and proc_s < 60.0),
        "serialization_sample_claims": len(sample_for_ser),
        "serialization_sample_seconds": round(ser_s, 4),
        "serialization_sample_bytes": ser_bytes,
        "memory_after_warmup": mem_after_warmup,
        "memory_after_processing": mem_after_proc,
        "outcome_counts": dict(sorted(edit_counts.items())),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark PS3 High-Throughput Rules Engine.")
    parser.add_argument("--lines", type=int, default=1_000_000, help="Exact claim lines to process.")
    parser.add_argument("--seed", type=int, default=20270101, help="Deterministic RNG seed.")
    parser.add_argument("--output-json", type=str, default=None, help="Optional JSON report path.")
    args = parser.parse_args()

    mem_start = get_memory_mb()
    t_load0 = time.perf_counter()
    repo = RuleRepository()
    repo.load_all()
    load_s = time.perf_counter() - t_load0
    mem_after_load = get_memory_mb()

    manager = RuleHotReloadManager(repo)

    t_gen0 = time.perf_counter()
    claims, gen_stats = generate_benchmark_claims(repo, target_lines=args.lines, seed=args.seed)
    gen_s = time.perf_counter() - t_gen0
    mem_after_gen = get_memory_mb()

    bench = run_baseline_benchmark(claims, manager)

    report = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "rule_loading": {
            "snapshot_id": repo.snapshot.snapshot_id,
            "total_ptp_rows": repo.snapshot.total_ptp_rows,
            "total_mue_rows": repo.snapshot.total_mue_rows,
            "rule_load_seconds": round(load_s, 4),
            "memory_start": mem_start,
            "memory_after_load": mem_after_load,
        },
        "dataset_generation": {
            "generation_seconds": round(gen_s, 4),
            "memory_after_generation": mem_after_gen,
            **gen_stats,
        },
        "benchmark": bench,
    }

    print(json.dumps(report, indent=2))
    if args.output_json:
        out_path = Path(args.output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
