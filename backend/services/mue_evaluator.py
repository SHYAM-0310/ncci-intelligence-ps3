"""CMS NCCI Medically Unlikely Edit (MUE) evaluator for Stage 4.

Evaluates claim lines against an isolated quarterly CMS MUE table loaded via
Stage 1 RuleRepository and resolved via Stage 2 QuarterResolution.

Key guarantees:
- Strict category isolation: 'practitioner', 'hospital', and 'dme' never fall
  back to one another.
- Exact CMS MAI adjudication semantics:
    * MAI 1 (Line Edit): Evaluated strictly per individual claim line. Separate
      lines with the same HCPCS/DOS are NEVER summed.
    * MAI 2 (Date of Service Edit: Policy): Aggregates reported units across
      all lines sharing (beneficiary_id, provider_id, date_of_service,
      procedure_code). Absolute policy limit (not bypassable by routine
      modifier or clinical exception).
    * MAI 3 (Date of Service Edit: Clinical): Aggregates reported units across
      the same (beneficiary_id, provider_id, date_of_service, procedure_code)
      scope. Clinical benchmark — distinguishable from MAI 2 and potentially
      appealable/reconsiderable with supporting clinical documentation.
- Never confuses line count with units of service; missing units yield
  MISSING_UNITS explicitly.
- Missing beneficiary/provider/DOS for MAI 2 or MAI 3 yields
  MISSING_GROUPING_INFO explicitly (never groups unrelated/null keys together).
- Explicitly documents whether DOS aggregation covers only a single claim vs
  a multi-claim batch (never falsely claims complete cross-claim coverage).
- Rejects SIMULATION resolutions unless allow_simulation=True is passed
  explicitly; labels simulated outputs unmistakably.
- Does NOT implement PTP+MUE combined pipeline, full explanation service,
  hot reload, API endpoints, or frontend logic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal, Sequence

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUERule, MUESetting, VALID_MUE_SETTINGS
from backend.services.quarter_resolver import QuarterResolution
from backend.services.rule_repository import RuleRepository

MUEOutcome = Literal[
    "MUE_NOT_EXCEEDED",
    "MUE_MAI1_EXCEEDED",
    "MUE_MAI2_EXCEEDED",
    "MUE_MAI3_EXCEEDED",
    "MISSING_UNITS",
    "MISSING_GROUPING_INFO",
    "UNSUPPORTED_OR_UNRESOLVED",
    "NO_APPLICABLE_MUE_RULE",
]

AggregationScope = Literal["SINGLE_CLAIM", "MULTI_CLAIM_BATCH"]

MAIAdjudicationType = Literal[
    "LINE_LEVEL_EDIT",
    "ABSOLUTE_POLICY_DOS_EDIT",
    "CLINICAL_BENCHMARK_DOS_EDIT",
    "NONE",
]


@dataclass(frozen=True, slots=True)
class MUEEvaluationResult:
    """Structured, immutable outcome for one evaluated MUE check (line or DOS group)."""

    claim_id: str | None
    claim_ids: tuple[str, ...]
    claim_line_ids: tuple[str, ...]
    beneficiary_id: str | None
    provider_id: str | None
    procedure_code: str | None
    reported_units: int | None
    aggregated_units: int | None
    mue_value: int | None
    mai_code: int | None
    mai_label: str | None
    mai_adjudication_type: MAIAdjudicationType
    date_of_service: str | None
    selected_quarter: str
    category: MUESetting
    rule_id: str | None
    outcome: MUEOutcome
    reason_code: str
    rationale: str | None
    source_filename: str | None
    source_sha256: str | None
    aggregation_scope_note: str | None
    resolution_mode: str
    is_simulated: bool
    limitation_note: str | None = None


@dataclass(frozen=True, slots=True)
class MUEReport:
    """Aggregated immutable MUE evaluation output for a claim or claim batch."""

    selected_quarter: str
    category: MUESetting
    aggregation_scope: AggregationScope
    resolution_mode: str
    is_simulated: bool
    evaluated_line_count: int
    results: tuple[MUEEvaluationResult, ...]
    limitation_note: str | None = None
    skipped_non_violating_count: int = 0

    @property
    def exceeded_count(self) -> int:
        return sum(
            1
            for r in self.results
            if r.outcome in ("MUE_MAI1_EXCEEDED", "MUE_MAI2_EXCEEDED", "MUE_MAI3_EXCEEDED")
        )


def _build_rule_id(rule: MUERule) -> str:
    return f"MUE:{rule.quarter}:{rule.category}:{rule.procedure_code}:MAI{rule.mai_code}"


def _clean_key_part(value: str | None) -> str | None:
    if value is None:
        return None
    s = value.strip()
    return s if s else None


class MUEEvaluator:
    """Stateless CMS NCCI MUE evaluator with snapshot-isolated O(1) table caching."""

    def __init__(self, repository: RuleRepository) -> None:
        self._repository = repository
        # Direct snapshot-isolated references to immutable quarter/category MUE maps
        self._table_cache: dict[tuple[str, str, str], dict[str, MUERule]] = {}
        self._cached_snapshot_id: str | None = None
        # Fallback bounded cache for mock repositories without _get_mue_table
        self._fallback_cache: dict[tuple[str, str, str], MUERule | None] = {}
        self._fallback_verified_quarters: set[tuple[str, str]] = set()
        self._cache_hits = 0
        self._cache_misses = 0

    def _evict_if_snapshot_changed(self, snapshot_id: str) -> None:
        if self._cached_snapshot_id is not None and self._cached_snapshot_id != snapshot_id:
            self._table_cache.clear()
            self._fallback_cache.clear()
            self._fallback_verified_quarters.clear()
        self._cached_snapshot_id = snapshot_id

    def clear_cache(self) -> None:
        """Deterministically clear cached MUE table references and lookup entries."""
        self._table_cache.clear()
        self._fallback_cache.clear()
        self._fallback_verified_quarters.clear()
        self._cache_hits = 0
        self._cache_misses = 0

    def cache_stats(self) -> dict[str, int | str | None]:
        """Return MUE cache telemetry for testing and profiling."""
        return {
            "hits": self._cache_hits,
            "misses": self._cache_misses,
            "cached_tables": len(self._table_cache),
            "fallback_entries": len(self._fallback_cache),
            "snapshot_id": self._cached_snapshot_id,
        }

    def _resolve_mue_table(self, quarter: str, category: MUESetting) -> dict[str, MUERule] | None:
        """Return direct immutable dict[code, MUERule] for real repositories, else None."""
        repo = self._repository
        if not hasattr(repo, "_get_mue_table") or not getattr(repo, "is_loaded", False):
            return None
        snap_id = repo.snapshot.snapshot_id
        self._evict_if_snapshot_changed(snap_id)
        key = (snap_id, quarter, category)
        cached = self._table_cache.get(key)
        if cached is not None:
            self._cache_hits += 1
            return cached
        self._cache_misses += 1
        mue_map = repo._get_mue_table(quarter, category)
        self._table_cache[key] = mue_map
        return mue_map

    def _lookup_fallback_rule(self, quarter: str, category: MUESetting, code_upper: str) -> MUERule | None:
        key = (quarter, category, code_upper)
        if key in self._fallback_cache:
            self._cache_hits += 1
            return self._fallback_cache[key]
        self._cache_misses += 1
        rule = self._repository.get_mue_rule(quarter, category, code_upper)
        if len(self._fallback_cache) < 65536:
            self._fallback_cache[key] = rule
        return rule

    def evaluate(
        self,
        claim_lines: Sequence[CanonicalClaimLine],
        resolution: QuarterResolution,
        category: MUESetting,
        *,
        aggregation_scope: AggregationScope = "SINGLE_CLAIM",
        allow_simulation: bool = False,
        include_non_violating: bool = True,
    ) -> MUEReport:
        """Evaluate claim lines against the resolved quarterly MUE table.

        Parameters
        ----------
        claim_lines:
            Lines belonging to one claim (aggregation_scope='SINGLE_CLAIM') or
            multiple claims in a batch (aggregation_scope='MULTI_CLAIM_BATCH').
        resolution:
            Stage 2 QuarterResolution providing selected_quarter, DOS, and mode.
        category:
            'practitioner', 'hospital', or 'dme' (strictly isolated).
        aggregation_scope:
            Explicitly declares whether MAI 2 / MAI 3 DOS aggregation sees only
            a single claim or a multi-claim batch.
        allow_simulation:
            Must be True to evaluate a SIMULATION QuarterResolution.
        """
        if category not in VALID_MUE_SETTINGS:
            raise ValueError(
                f"Invalid MUE category: {category!r} (expected one of {sorted(VALID_MUE_SETTINGS)})"
            )
        if aggregation_scope not in ("SINGLE_CLAIM", "MULTI_CLAIM_BATCH"):
            raise ValueError(f"Invalid aggregation_scope: {aggregation_scope!r}")

        if resolution.is_simulated and not allow_simulation:
            raise ValueError(
                f"Simulated QuarterResolution ({resolution.selected_quarter} for DOS "
                f"{resolution.date_of_service}) rejected. Pass allow_simulation=True explicitly "
                "to evaluate under SIMULATION mode."
            )

        quarter = resolution.selected_quarter
        # Resolve direct immutable table once per evaluate() — eliminates redundant "00000" lookups!
        mue_map = self._resolve_mue_table(quarter, category)
        if mue_map is None:
            qkey = (quarter, category)
            if qkey not in self._fallback_verified_quarters:
                self._repository.get_mue_rule(quarter, category, "00000")
                self._fallback_verified_quarters.add(qkey)

        results: list[MUEEvaluationResult] = []
        skipped_non_violating = 0
        # Grouping bucket for MAI 2 and MAI 3: (bene, prov, dos, code) -> (rule, list[line])
        dos_groups: dict[tuple[str, str, str, str], tuple[MUERule, list[CanonicalClaimLine]]] = {}
        group_order: list[tuple[str, str, str, str]] = []

        scope_note = (
            "SINGLE_CLAIM_SCOPE: aggregation covers only lines supplied for this claim; "
            "cross-claim units for the same beneficiary/provider/DOS are not visible."
            if aggregation_scope == "SINGLE_CLAIM"
            else "MULTI_CLAIM_BATCH_SCOPE: aggregation covers all lines present in this batch "
            "matching (beneficiary_id, provider_id, date_of_service, procedure_code)."
        ) if include_non_violating else None

        for line in claim_lines:
            code = _clean_key_part(line.procedure_code)
            code_upper = code.upper() if code else None
            line_dos = _clean_key_part(line.date_of_service)

            if code_upper is None:
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=None,
                        dos=line_dos or resolution.date_of_service,
                        resolution=resolution,
                        category=category,
                        outcome="UNSUPPORTED_OR_UNRESOLVED",
                        reason_code="MUE_MISSING_PROCEDURE_CODE",
                        rule=None,
                        agg_units=None,
                        mai_type="NONE",
                        scope_note=None,
                    )
                )
                continue

            # In strict mode, guard against accidentally mixing a line from another DOS
            if not resolution.is_simulated and line_dos is not None and line_dos != resolution.date_of_service:
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=code_upper,
                        dos=line_dos,
                        resolution=resolution,
                        category=category,
                        outcome="UNSUPPORTED_OR_UNRESOLVED",
                        reason_code="MUE_LINE_DOS_MISMATCH_RESOLUTION",
                        rule=None,
                        agg_units=None,
                        mai_type="NONE",
                        scope_note=None,
                    )
                )
                continue

            rule = (
                mue_map.get(code_upper)
                if mue_map is not None
                else self._lookup_fallback_rule(quarter, category, code_upper)
            )
            if rule is None:
                if not include_non_violating:
                    skipped_non_violating += 1
                    continue
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=code_upper,
                        dos=line_dos or resolution.date_of_service,
                        resolution=resolution,
                        category=category,
                        outcome="NO_APPLICABLE_MUE_RULE",
                        reason_code="MUE_RULE_NOT_FOUND_IN_RELEASE",
                        rule=None,
                        agg_units=None,
                        mai_type="NONE",
                        scope_note=None,
                    )
                )
                continue

            # Never confuse line count with reported units of service!
            if line.units is None:
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=code_upper,
                        dos=line_dos or resolution.date_of_service,
                        resolution=resolution,
                        category=category,
                        outcome="MISSING_UNITS",
                        reason_code="MUE_MISSING_REPORTED_UNITS",
                        rule=rule,
                        agg_units=None,
                        mai_type=self._mai_type(rule.mai_code),
                        scope_note=None,
                    )
                )
                continue

            if isinstance(line.units, bool) or not isinstance(line.units, int) or line.units < 0:
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=code_upper,
                        dos=line_dos or resolution.date_of_service,
                        resolution=resolution,
                        category=category,
                        outcome="UNSUPPORTED_OR_UNRESOLVED",
                        reason_code="MUE_INVALID_REPORTED_UNITS",
                        rule=rule,
                        agg_units=None,
                        mai_type=self._mai_type(rule.mai_code),
                        scope_note=None,
                    )
                )
                continue

            # MAI 1: Strictly line-level evaluation (NEVER sum across separate lines!)
            if rule.mai_code == 1:
                exceeded = line.units > rule.mue_value
                if not exceeded and not include_non_violating:
                    skipped_non_violating += 1
                    continue
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=code_upper,
                        dos=line_dos or resolution.date_of_service,
                        resolution=resolution,
                        category=category,
                        outcome="MUE_MAI1_EXCEEDED" if exceeded else "MUE_NOT_EXCEEDED",
                        reason_code=(
                            "MUE_MAI1_LINE_UNITS_EXCEEDED"
                            if exceeded
                            else "MUE_MAI1_WITHIN_LINE_LIMIT"
                        ),
                        rule=rule,
                        agg_units=line.units,
                        mai_type="LINE_LEVEL_EDIT",
                        scope_note="LINE_LEVEL_ONLY: MAI 1 evaluates each claim line independently.",
                    )
                )
                continue

            # MAI 2 & MAI 3: Date-of-Service aggregation requires beneficiary, provider, DOS, and code
            bene_id = _clean_key_part(line.beneficiary_id)
            prov_id = _clean_key_part(line.provider_id)
            if bene_id is None or prov_id is None or line_dos is None:
                results.append(
                    self._simple_result(
                        line=line,
                        procedure_code=code_upper,
                        dos=line_dos,
                        resolution=resolution,
                        category=category,
                        outcome="MISSING_GROUPING_INFO",
                        reason_code="MUE_DOS_MISSING_GROUPING_KEY",
                        rule=rule,
                        agg_units=None,
                        mai_type=self._mai_type(rule.mai_code),
                        scope_note=scope_note,
                    )
                )
                continue

            gkey = (bene_id, prov_id, line_dos, code_upper)
            if gkey not in dos_groups:
                dos_groups[gkey] = (rule, [line])
                group_order.append(gkey)
            else:
                dos_groups[gkey][1].append(line)

        # Evaluate MAI 2 & MAI 3 grouped buckets in deterministic encounter order
        for gkey in group_order:
            bene_id, prov_id, dos_val, code_upper = gkey
            rule, glines = dos_groups[gkey]
            total_units = sum(ln.units for ln in glines if ln.units is not None)
            claim_ids = tuple(dict.fromkeys(ln.claim_id for ln in glines if ln.claim_id))
            line_ids = tuple(ln.claim_line_id for ln in glines)
            exceeded = total_units > rule.mue_value
            if not exceeded and not include_non_violating:
                skipped_non_violating += 1
                continue
            primary_claim_id = claim_ids[0] if len(claim_ids) == 1 else None
            reported_units_val = total_units if len(glines) == 1 else None

            if rule.mai_code == 2:
                outcome: MUEOutcome = "MUE_MAI2_EXCEEDED" if exceeded else "MUE_NOT_EXCEEDED"
                reason = (
                    "MUE_MAI2_DOS_POLICY_EXCEEDED_NON_BYPASSABLE"
                    if exceeded
                    else "MUE_MAI2_WITHIN_DOS_POLICY_LIMIT"
                )
                mai_type: MAIAdjudicationType = "ABSOLUTE_POLICY_DOS_EDIT"
            else:
                outcome = "MUE_MAI3_EXCEEDED" if exceeded else "MUE_NOT_EXCEEDED"
                reason = (
                    "MUE_MAI3_DOS_CLINICAL_EXCEEDED_APPEALABLE"
                    if exceeded
                    else "MUE_MAI3_WITHIN_DOS_CLINICAL_LIMIT"
                )
                mai_type = "CLINICAL_BENCHMARK_DOS_EDIT"

            results.append(
                MUEEvaluationResult(
                    claim_id=primary_claim_id,
                    claim_ids=claim_ids,
                    claim_line_ids=line_ids,
                    beneficiary_id=bene_id,
                    provider_id=prov_id,
                    procedure_code=code_upper,
                    reported_units=reported_units_val,
                    aggregated_units=total_units,
                    mue_value=rule.mue_value,
                    mai_code=rule.mai_code,
                    mai_label=rule.mai_label,
                    mai_adjudication_type=mai_type,
                    date_of_service=dos_val,
                    selected_quarter=quarter,
                    category=category,
                    rule_id=_build_rule_id(rule),
                    outcome=outcome,
                    reason_code=reason,
                    rationale=rule.rationale,
                    source_filename=rule.source_filename,
                    source_sha256=rule.source_sha256,
                    aggregation_scope_note=scope_note,
                    resolution_mode=resolution.mode,
                    is_simulated=resolution.is_simulated,
                    limitation_note=resolution.limitation_note,
                )
            )

        return MUEReport(
            selected_quarter=quarter,
            category=category,
            aggregation_scope=aggregation_scope,
            resolution_mode=resolution.mode,
            is_simulated=resolution.is_simulated,
            evaluated_line_count=len(claim_lines),
            results=tuple(results),
            limitation_note=resolution.limitation_note,
            skipped_non_violating_count=skipped_non_violating,
        )

    @staticmethod
    def _mai_type(mai_code: int) -> MAIAdjudicationType:
        if mai_code == 1:
            return "LINE_LEVEL_EDIT"
        if mai_code == 2:
            return "ABSOLUTE_POLICY_DOS_EDIT"
        if mai_code == 3:
            return "CLINICAL_BENCHMARK_DOS_EDIT"
        return "NONE"

    @staticmethod
    def _simple_result(
        *,
        line: CanonicalClaimLine,
        procedure_code: str | None,
        dos: str | None,
        resolution: QuarterResolution,
        category: MUESetting,
        outcome: MUEOutcome,
        reason_code: str,
        rule: MUERule | None,
        agg_units: int | None,
        mai_type: MAIAdjudicationType,
        scope_note: str | None,
    ) -> MUEEvaluationResult:
        cid = _clean_key_part(line.claim_id)
        return MUEEvaluationResult(
            claim_id=cid,
            claim_ids=(cid,) if cid else (),
            claim_line_ids=(line.claim_line_id,),
            beneficiary_id=_clean_key_part(line.beneficiary_id),
            provider_id=_clean_key_part(line.provider_id),
            procedure_code=procedure_code,
            reported_units=line.units,
            aggregated_units=agg_units,
            mue_value=rule.mue_value if rule else None,
            mai_code=rule.mai_code if rule else None,
            mai_label=rule.mai_label if rule else None,
            mai_adjudication_type=mai_type,
            date_of_service=dos,
            selected_quarter=resolution.selected_quarter,
            category=category,
            rule_id=_build_rule_id(rule) if rule else None,
            outcome=outcome,
            reason_code=reason_code,
            rationale=rule.rationale if rule else None,
            source_filename=rule.source_filename if rule else None,
            source_sha256=rule.source_sha256 if rule else None,
            aggregation_scope_note=scope_note,
            resolution_mode=resolution.mode,
            is_simulated=resolution.is_simulated,
            limitation_note=resolution.limitation_note,
        )
