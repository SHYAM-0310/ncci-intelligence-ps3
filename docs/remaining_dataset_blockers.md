# Remaining Dataset Limitations (All Actionable Blockers Resolved)

**Resolved Blocker:**
- ~~16 AMA-CPT-license-gated full CMS NCCI PTP archives (`v323r0` Q4 2026 & `v330r0` Q1 2027)~~ — **RESOLVED (`16 / 16` downloaded by user, copied, extracted, validated, standardized, and `RECONCILED`).**

---

## Remaining External / Permanent Limitations (Cannot Be Resolved Programmatically)

1. **Historical 2008–2010 CMS NCCI Tables (`NOT AVAILABLE` publicly):**
   - CMS [MUE Archive](https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-medically-unlikely-edit-mue-archive) starts at `2020`; active PTP pages publish Q4 2026 & Q1 2027 only.
   - Official CMS contact for historical inquiries: `NCCIPTPMUE@cms.hhs.gov`.
   - Phase 3 must keep strict historical DOS matching returning `NO_APPLICABLE_RULE_VERSION` on 2008–2010 dates unless an explicit Simulation Mode flag is enabled.
2. **DE-SynPUF Sample 1 schema gaps (preserved honestly):**
   - Missing CPT/HCPCS modifiers, billed units (`UOS`), line-level dates of service, and place-of-service (`POS`) codes (kept `None` in `normalized_claims/`; synthetic overlays isolated in `synthetic_enrichment/`).
   - Inpatient `HCPCS_CD_1..45` are 100% null (DRG / ICD-9-CM only).
   - Outpatient has `278` orphan `SEGMENT=2` rows (null DOS preserved) and `7,655` cross-segment `PRVDR_NUM` mismatches; Inpatient has `48` cross-segment `PRVDR_NUM` mismatches (all preserved verbatim).
3. **Native CMS raw duplicate row in PTP full tables:**
   - Each of the 4 full PTP tables contains exactly `1` exact duplicate row originating from CMS's raw files. Preserved verbatim without silent deletion.
4. **Confidential MUE values:**
   - CMS omits confidential MUE values from public quarterly tables.
