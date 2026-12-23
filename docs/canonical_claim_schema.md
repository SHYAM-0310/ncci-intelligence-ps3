# Canonical Claim-Line Schema — PS3 High-Throughput Rules Engine

Defined in [claim_schema.py](file:///d:/Workspace/Projects/EXL_HACKATHON/backend/models/claim_schema.py) and populated by [data_normalization.py](file:///d:/Workspace/Projects/EXL_HACKATHON/backend/utils/data_normalization.py).

Design principles:
1. **Claim-line grain** — wide CMS rows (`HCPCS_CD_1..13` in Carrier, `HCPCS_CD_1..45` in Outpatient) are unpivoted to one record per service line.
2. **Zero silent fabrication** — fields absent from DE-SynPUF (`modifier_1..4`, `units`, `place_of_service`) remain `None` in `datasets/processed/normalized_claims/`.
3. **Explicit provenance** — every record carries `source_dataset`, `is_synthetic_field`, `synthetic_fields`, and `synthetic_generation_method`.
4. **String identifiers** — `claim_id`, `beneficiary_id`, `provider_id`, and `procedure_code` are preserved as strings to prevent integer precision loss or dropped leading zeros.

---

## Complete Field Mapping Table

| Canonical Field | Type | Null? | Carrier Source | Outpatient Source | Inpatient Source | Transformation | Direct? | Synthetic Needed? | PTP Req. | MUE Req. |
|---|---|---|---|---|---|---|---|---|---|---|
| `claim_id` | `str` | No | `CLM_ID` | `CLM_ID` | `CLM_ID` | Strip whitespace; keep as string. | Yes | No | Mandatory | Mandatory |
| `claim_line_id` | `str` | No | `CLM_ID` + slot `1..13` | `CLM_ID` + `SEGMENT` + slot `1..45` | `CLM_ID` + `SEGMENT` + `L00` | `{CLM_ID}-L{idx:02d}` or `{CLM_ID}-S{SEGMENT}-L{idx:02d}`. | Derived | No | Mandatory | Mandatory |
| `beneficiary_id` | `str` | No | `DESYNPUF_ID` | `DESYNPUF_ID` | `DESYNPUF_ID` | Strip whitespace. | Yes | No | Mandatory | Mandatory |
| `segment_number` | `int \| None` | Yes | N/A (`None`) | `SEGMENT` | `SEGMENT` | Parse integer (`1`, `2`, ...). | Partial | No | Optional | Optional |
| `provider_id` | `str \| None` | Yes | `PRF_PHYSN_NPI_{i}` | `PRVDR_NUM` (fallback `AT_PHYSN_NPI`) | `PRVDR_NUM` (fallback `AT_PHYSN_NPI`) | Strip whitespace; preserve leading zeros. | Yes | No | Mandatory | Mandatory |
| `date_of_service` | `str \| None` (`YYYY-MM-DD`) | Yes | `CLM_FROM_DT` (claim-level proxy) | `CLM_FROM_DT` (inherited from `SEGMENT=1` if blank) | `CLM_FROM_DT` (inherited from `SEGMENT=1` if blank) | `YYYYMMDD` → ISO `YYYY-MM-DD`. Remains `None` for 278 orphan Outpatient `SEGMENT=2` rows. | Partial | Opt-in for line-level DOS | Mandatory | Mandatory |
| `claim_from_date` | `str \| None` | Yes | `CLM_FROM_DT` | `CLM_FROM_DT` (inherited if `SEGMENT=2`) | `CLM_FROM_DT` (inherited if `SEGMENT=2`) | ISO `YYYY-MM-DD`. | Yes | No | Recommended | Recommended |
| `claim_thru_date` | `str \| None` | Yes | `CLM_THRU_DT` | `CLM_THRU_DT` (inherited if `SEGMENT=2`) | `CLM_THRU_DT` (inherited if `SEGMENT=2`) | ISO `YYYY-MM-DD`. | Yes | No | Recommended | Recommended |
| `procedure_code` | `str \| None` | Yes | `HCPCS_CD_{i}` (`1..13`) | `HCPCS_CD_{i}` (`1..45`) | `None` (100% null in Sample 1) | Uppercase, strip whitespace. | Partial | No | Mandatory | Mandatory |
| `modifier_1` | `str \| None` | Yes | *Not in source* | *Not in source* | *Not in source* | `None` in normalized raw claims. | **No** | **Yes** (separate overlay) | **Conditional** (for mod ind `1`) | Optional |
| `modifier_2` | `str \| None` | Yes | *Not in source* | *Not in source* | *Not in source* | `None` in normalized raw claims. | **No** | Optional | Conditional | Optional |
| `modifier_3` | `str \| None` | Yes | *Not in source* | *Not in source* | *Not in source* | `None` in normalized raw claims. | **No** | Optional | Conditional | Optional |
| `modifier_4` | `str \| None` | Yes | *Not in source* | *Not in source* | *Not in source* | `None` in normalized raw claims. | **No** | Optional | Conditional | Optional |
| `units` | `int \| None` | Yes | *Not in source* | *Not in source* | *Not in source* | `None` in normalized raw claims. | **No** | **Yes** (separate overlay) | Optional | **Mandatory** |
| `diagnosis_codes` | `list[str]` | No | `LINE_ICD9_DGNS_CD_{i}` + `ICD9_DGNS_CD_1..8` | `ADMTNG_ICD9_DGNS_CD` + `ICD9_DGNS_CD_1..10` | `ADMTNG_ICD9_DGNS_CD` + `ICD9_DGNS_CD_1..10` | Deduplicated ordered list of non-empty ICD-9-CM codes. | Yes | No | Optional | Optional |
| `icd9_procedure_codes` | `list[str]` | No | N/A (`[]`) | `ICD9_PRCDR_CD_1..6` | `ICD9_PRCDR_CD_1..6` | Ordered list of non-empty ICD-9-CM procedure codes. | Partial | No | Optional | Optional |
| `place_of_service` | `str \| None` | Yes | *Not in source* | *Not in source* | *Not in source* | `None` in normalized raw claims. | **No** | **Yes** (separate overlay) | Recommended | Recommended |
| `claim_type` | `str` (`Literal`) | No | `'carrier'` | `'outpatient'` | `'inpatient'` | Enum inferred from source file (`carrier` \| `outpatient` \| `inpatient` \| `dme`). | Derived | No | Mandatory | Mandatory |
| `line_allowed_amount` | `float \| None` | Yes | `LINE_ALOWD_CHRG_AMT_{i}` | N/A (`None`) | N/A (`None`) | Float parse. | Partial | No | Optional | Optional |
| `line_paid_amount` | `float \| None` | Yes | `LINE_NCH_PMT_AMT_{i}` | N/A (`None`) | N/A (`None`) | Float parse. | Partial | No | Optional | Optional |
| `claim_paid_amount` | `float \| None` | Yes | N/A (`None`) | `CLM_PMT_AMT` | `CLM_PMT_AMT` | Float parse. | Partial | No | Optional | Optional |
| `source_dataset` | `str` | No | Source CSV basename | Source CSV basename | Source CSV basename | Lineage tracking. | Derived | No | Recommended | Recommended |
| `is_synthetic_field` | `bool` | No | `False` | `False` | `False` | `False` in raw normalized claims; `True` in synthetic overlay. | Derived | No | Mandatory | Mandatory |
| `synthetic_fields` | `list[str]` | No | `[]` | `[]` | `[]` | Lists enriched fields when `is_synthetic_field=True`. | Derived | No | Recommended | Recommended |
| `synthetic_generation_method` | `str \| None` | Yes | `None` | `None` | `None` | Documents algorithm & seed when `is_synthetic_field=True`. | Derived | No | Optional | Optional |

---

## Validation Rules Enforced (`validate_canonical_record`)

- Required non-empty strings: `claim_id`, `claim_line_id`, `beneficiary_id`, `claim_type`, `source_dataset`.
- `claim_type` must be in `{"carrier", "outpatient", "inpatient", "dme"}`.
- Dates (`date_of_service`, `claim_from_date`, `claim_thru_date`) must be `None` or valid ISO `YYYY-MM-DD`.
- `units` must be `None` or a non-negative integer (booleans rejected).
- `modifier_1..4` must be `None` or exactly 2 characters.
- `is_synthetic_field` consistency invariant: if `False`, `synthetic_fields` must be empty and `synthetic_generation_method` must be `None`; if `True`, both must be populated.
- Unique `claim_line_id` across every dataset partition.
