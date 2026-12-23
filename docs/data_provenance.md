# Data Provenance & Layout Guide — Phase 2.5

All dataset lineage, URLs, download timestamps, SHA-256 checksums, sizes, archive validation statuses, extraction statuses, record counts, schema statuses, completeness statuses, and license notes are tracked centrally in:

- **[master_manifest.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/master_manifest.json)** (28 entries: all 16 validated full PTP archives, 2 PTP delta archives, 6 full MUE tables, and 4 DE-SynPUF Sample 1 archives)
- **[download_manifest.json](file:///d:/Workspace/Projects/EXL_HACKATHON/docs/download_manifest.json)** (download-time provenance log)
- **[final_validation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/final_validation_report.json)** (`COMPLETE`, `100.0%`, `27/27`)
- **[engine_readiness_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/manifests/engine_readiness_report.json)** (`READY_WITH_DOCUMENTED_LIMITATIONS`, exit `0` normal & `--strict-ptp`)
- **[rules_metadata.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/processed/rules/rules_metadata.json)** (standardized rule Parquets index, schema v2.0.0)
- **[ptp_reconciliation_report.json](file:///d:/Workspace/Projects/EXL_HACKATHON/datasets/processed/rules/ptp_reconciliation_report.json)** (`RECONCILED`)

---

## Immutable Raw Storage Structure

To avoid duplicating ~2.8 GB of raw DE-SynPUF files already verified in place, the repository retains the existing `datasets/{ptp,mue,desynpuf}/` raw layout alongside `datasets/processed/` and `datasets/manifests/`. Logical quarters (`2026_Q4`, `2027_Q1`, `2008_to_2010`) are tracked inside `master_manifest.json` and preserved in original CMS archive/folder names:

```text
datasets/
├── ptp/
│   ├── practitioner/        # Q1 2027 delta ZIP+extracted (+ target for 8 manual full ZIPs)
│   └── hospital/            # Q1 2027 delta ZIP+extracted (+ target for 8 manual full ZIPs)
├── mue/
│   ├── practitioner/        # Q4 2026 full, Q1 2027 full (_R1), Q1 2027 changes (_R)
│   ├── hospital/            # Q4 2026 full, Q1 2027 full (_R1), Q1 2027 changes (_R)
│   └── dme/                 # Q4 2026 full, Q1 2027 full, Q1 2027 changes
├── desynpuf/
│   ├── carrier_claims/      # Sample 1A & 1B ZIPs + CSVs (read-only originals)
│   ├── inpatient_claims/    # Sample 1 ZIP + CSV (read-only original)
│   └── outpatient_claims/   # Sample 1 ZIP + CSV (read-only original)
├── processed/
│   ├── normalized_claims/   # Raw unpivoted Parquets (is_synthetic_field=False)
│   ├── synthetic_enrichment/# Separate deterministic overlay Parquets (is_synthetic_field=True)
│   └── test_fixtures/       # CMS-grounded expected_edit_scenarios.json
└── manifests/
    ├── master_manifest.json
    └── final_validation_report.json
```

---

## Immutability & Reproducibility Rules

1. Raw ZIPs and extracted CSV/TXT/XLSX files under `datasets/{ptp,mue,desynpuf}/` are **never** modified or overwritten.
2. Original ZIP archives are always preserved alongside extracted files.
3. Processed Parquet outputs are strictly separated into `normalized_claims/` (`is_synthetic_field=False`) and `synthetic_enrichment/` (`is_synthetic_field=True`).
4. Large raw/processed data files are excluded from Git via `.gitignore`; scripts, docs, manifests, and small validation metadata remain version-controlled.
5. Note on `docs/` manifests: `datasets/manifests/` is kept trackable if needed (currently `.gitignore` only ignores `*.zip`, `*.csv`, `*.txt`, `*.xlsx`, `*.xls`, `*.pdf`, `*.part`, and `*.parquet`, so JSON manifests are tracked cleanly).
