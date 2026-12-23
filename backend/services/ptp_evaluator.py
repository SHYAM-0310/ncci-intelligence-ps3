"""CMS NCCI Procedure-to-Procedure (PTP) rule evaluator for Stage 3.

Evaluates claim lines against an isolated quarterly CMS PTP table loaded via
Stage 1 RuleRepository and resolved via Stage 2 QuarterResolution.

Key guarantees:
- Strictly ordered matching: (Column 1, Column 2) is NEVER reversed.
- Indexed lookup using a lazy per-(snapshot_id, quarter, category) adjacency
  index built once without modifying Stage 1 RuleRepository; avoids O(n^2)
  scans across all claim-line pairs.
- Exact CMS modifier-indicator handling:
    * '0': PTP conflict; modifiers can never bypass.
    * '1': Distinguishes no modifier, invalid/unsupported modifier, potential
           unverified bypass (NEEDS_MODIFIER_VALIDATION), and explicitly
           validated bypass (BYPASSED_CONFLICT). Never silently accepts a
           modifier string alone as clinically validated.
    * '9': Not applicable; excluded from conflict reporting.
- Preserves multi-span historical rules via Stage 1 history_index and
  deduplicates identical applicable source rows (e.g., native CMS duplicate
  ('88108', '88162', '1996-01-01', '1996-01-01', '9')).
- Rejects SIMULATION resolutions unless allow_simulation=True is passed
  explicitly; labels simulated outputs unmistakably.
- Does NOT implement MUE evaluation, full explanation formatting, hot reload,
  API endpoints, or frontend logic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable, Literal, Sequence

import numpy as np

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import PTPSetting, PTPRule, VALID_PTP_SETTINGS
from backend.services.quarter_resolver import QuarterResolution
from backend.services.rule_repository import (
    CODE_ID_BITS,
    CODE_ID_MASK,
    DEL_ACTIVE_SENTINEL,
    RuleRepository,
    is_span_effective_int,
    pack_pair_key,
    parse_date_to_yyyymmdd,
)

PTPOutcome = Literal[
    "PTP_CONFLICT",
    "BYPASSED_CONFLICT",
    "NOT_APPLICABLE",
    "NEEDS_MODIFIER_VALIDATION",
    "NO_MATCHING_PTP_EDIT",
]

ModifierBypassStatus = Literal[
    "MODIFIER_NOT_ALLOWED",
    "NO_APPLICABLE_MODIFIER",
    "POTENTIAL_BYPASS_UNVERIFIED",
    "VALIDATED_BYPASS",
    "INVALID_OR_UNSUPPORTED_MODIFIER",
    "EDIT_NOT_APPLICABLE",
    "NOT_EVALUATED",
]

# Official CMS NCCI-associated bypass modifier sets (CMS NCCI Policy Manual Ch. 1, Sec. E)
DISTINCT_SERVICE_MODIFIERS: frozenset[str] = frozenset({"59", "XE", "XP", "XS", "XU"})
ANATOMIC_SITE_MODIFIERS: frozenset[str] = frozenset({
    "LT", "RT",
    "E1", "E2", "E3", "E4",
    "FA", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9",
    "TA", "T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9",
    "LC", "LD", "LM", "RC", "RI",
})
NCCI_ASSOCIATED_MODIFIERS: frozenset[str] = DISTINCT_SERVICE_MODIFIERS | ANATOMIC_SITE_MODIFIERS

# Optional callback enabling callers with clinical/documentation context to validate a mod-1 bypass
BypassValidator = Callable[
    [PTPRule, CanonicalClaimLine, CanonicalClaimLine, tuple[str, ...]],
    bool,
]


@dataclass(frozen=True, slots=True)
class PTPEvaluationResult:
    """Structured, immutable outcome for one evaluated PTP pair within a claim."""

    claim_id: str | None
    column_1_line_id: str
    column_2_line_id: str
    column_1_code: str
    column_2_code: str
    rule_id: str
    modifier_indicator: str
    date_of_service: str
    selected_quarter: str
    category: PTPSetting
    outcome: PTPOutcome
    bypass_status: ModifierBypassStatus
    reason_code: str
    column_1_modifiers: tuple[str, ...]
    column_2_modifiers: tuple[str, ...]
    matched_ncci_modifiers: tuple[str, ...]
    rule_effective_date: str | None
    rule_deletion_date: str | None
    rule_rationale: str
    source_filename: str
    source_sha256: str
    resolution_mode: str
    is_simulated: bool
    limitation_note: str | None = None


@dataclass(frozen=True, slots=True)
class ClaimPTPReport:
    """Aggregated immutable PTP evaluation output for one claim."""

    claim_id: str | None
    selected_quarter: str
    date_of_service: str
    category: PTPSetting
    resolution_mode: str
    is_simulated: bool
    evaluated_line_count: int
    skipped_missing_code_count: int
    results: tuple[PTPEvaluationResult, ...]
    limitation_note: str | None = None

    @property
    def overall_status(self) -> PTPOutcome:
        if any(r.outcome == "PTP_CONFLICT" for r in self.results):
            return "PTP_CONFLICT"
        if any(r.outcome == "NEEDS_MODIFIER_VALIDATION" for r in self.results):
            return "NEEDS_MODIFIER_VALIDATION"
        if any(r.outcome == "BYPASSED_CONFLICT" for r in self.results):
            return "BYPASSED_CONFLICT"
        if any(r.outcome == "NOT_APPLICABLE" for r in self.results):
            return "NOT_APPLICABLE"
        return "NO_MATCHING_PTP_EDIT"


def _extract_modifiers(line: CanonicalClaimLine) -> tuple[str, ...]:
    mods: list[str] = []
    for raw in (line.modifier_1, line.modifier_2, line.modifier_3, line.modifier_4):
        if raw is not None:
            m = raw.strip().upper()
            if m and m not in mods:
                mods.append(m)
    return tuple(mods)


def _build_rule_id(rule: PTPRule) -> str:
    eff = rule.effective_date or "UNKNOWN"
    del_part = rule.deletion_date or "ACTIVE"
    return f"PTP:{rule.quarter}:{rule.category}:{rule.column_1}:{rule.column_2}:{eff}:{del_part}"


def _dedupe_rules(rules: tuple[PTPRule, ...]) -> tuple[PTPRule, ...]:
    """Deduplicate exact native CMS duplicate spans so one edit fires only once."""
    seen: set[tuple[str, str, str | None, str | None, str]] = set()
    unique: list[PTPRule] = []
    for rule in rules:
        key = (
            rule.column_1,
            rule.column_2,
            rule.effective_date,
            rule.deletion_date,
            rule.modifier_indicator,
        )
        if key not in seen:
            seen.add(key)
            unique.append(rule)
    return tuple(unique)


@dataclass(frozen=True, slots=True)
class _IntPTPAdjacency:
    """Compact snapshot-bound integer-keyed Column1 -> Column2 adjacency index."""

    snapshot_id: str
    quarter: str
    category: str
    exclude_not_applicable: bool
    # col1_id (int) -> frozenset of col2_id (int)
    adj: dict[int, frozenset[int]]
    edge_count: int

    def memory_bytes(self) -> int:
        import sys

        return (
            sys.getsizeof(self.adj)
            + sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in self.adj.items())
        )


def _build_int_adjacency(table: Any, snapshot_id: str, quarter: str, category: str, *, exclude_not_applicable: bool) -> _IntPTPAdjacency:
    """Build compact int-keyed col1_id -> frozenset(col2_id) directly from sorted_keys."""
    sk: np.ndarray = table.sorted_keys
    if exclude_not_applicable:
        keep_mask = table.mod_indicators != 9
        keys_view = sk[keep_mask] if not np.all(keep_mask) else sk
    else:
        keys_view = sk

    n = int(keys_view.shape[0])
    if n == 0:
        return _IntPTPAdjacency(snapshot_id, quarter, category, exclude_not_applicable, {}, 0)

    # Deduplicate adjacent identical packed keys in pure NumPy (keys_view is sorted)
    uniq_mask = np.empty(n, dtype=np.bool_)
    uniq_mask[0] = True
    if n > 1:
        uniq_mask[1:] = keys_view[1:] != keys_view[:-1]
    uniq_keys = keys_view[uniq_mask]

    u_c1 = uniq_keys >> CODE_ID_BITS
    u_c2 = uniq_keys & CODE_ID_MASK
    nu = int(uniq_keys.shape[0])

    starts = np.empty(nu, dtype=np.bool_)
    starts[0] = True
    if nu > 1:
        starts[1:] = u_c1[1:] != u_c1[:-1]
    start_idx = np.flatnonzero(starts)
    end_idx = np.empty_like(start_idx)
    end_idx[:-1] = start_idx[1:]
    end_idx[-1] = nu

    c1_list = u_c1.tolist()
    c2_list = u_c2.tolist()
    adj: dict[int, frozenset[int]] = {}
    for s, e in zip(start_idx.tolist(), end_idx.tolist()):
        adj[c1_list[s]] = frozenset(c2_list[s:e])

    return _IntPTPAdjacency(
        snapshot_id=snapshot_id,
        quarter=quarter,
        category=category,
        exclude_not_applicable=exclude_not_applicable,
        adj=adj,
        edge_count=nu,
    )


class PTPEvaluator:
    """Stateless-per-claim CMS NCCI PTP evaluator with integer-keyed adjacency lookup."""

    def __init__(self, repository: RuleRepository) -> None:
        self._repository = repository
        # Snapshot-isolated cache keyed by (snapshot_id, quarter, category, exclude_not_applicable)
        self._adj_cache: dict[tuple[str, str, str, bool], _IntPTPAdjacency] = {}
        self._cached_snapshot_id: str | None = None

    def _evict_if_snapshot_changed(self, snapshot_id: str) -> None:
        if self._cached_snapshot_id is not None and self._cached_snapshot_id != snapshot_id:
            self._adj_cache.clear()
        self._cached_snapshot_id = snapshot_id

    def _get_compact_table(self, quarter: str, category: str) -> Any | None:
        if not hasattr(self._repository, "_get_ptp_table") or not self._repository.is_loaded:
            return None
        return self._repository._get_ptp_table(quarter, category)

    def _get_int_adjacency(
        self,
        quarter: str,
        category: str,
        *,
        exclude_not_applicable: bool = True,
    ) -> tuple[Any, _IntPTPAdjacency] | None:
        """Return (compact_table, _IntPTPAdjacency) for real repositories, else None."""
        table = self._get_compact_table(quarter, category)
        if table is None or not hasattr(table, "sorted_keys"):
            return None
        snap_id = self._repository.snapshot.snapshot_id
        self._evict_if_snapshot_changed(snap_id)
        cache_key = (snap_id, quarter, category, exclude_not_applicable)
        cached = self._adj_cache.get(cache_key)
        if cached is not None:
            return table, cached

        built = _build_int_adjacency(
            table,
            snap_id,
            quarter,
            category,
            exclude_not_applicable=exclude_not_applicable,
        )
        self._adj_cache[cache_key] = built
        return table, built

    def warm_adjacency(
        self,
        quarter: str,
        category: PTPSetting,
        *,
        exclude_not_applicable: bool = True,
    ) -> int:
        """Pre-warm integer-keyed adjacency for one (quarter, category); returns edge count."""
        pair = self._get_int_adjacency(quarter, category, exclude_not_applicable=exclude_not_applicable)
        return pair[1].edge_count if pair is not None else 0

    def warm_all_adjacencies(self, *, exclude_not_applicable: bool = True) -> dict[tuple[str, str], int]:
        """Pre-warm integer-keyed adjacency for all PTP tables in the active snapshot."""
        if not self._repository.is_loaded:
            return {}
        counts: dict[tuple[str, str], int] = {}
        for quarter, category in sorted(self._repository.snapshot.ptp_metadata.keys()):
            counts[(quarter, category)] = self.warm_adjacency(
                quarter,
                category,  # type: ignore[arg-type]
                exclude_not_applicable=exclude_not_applicable,
            )
        return counts

    def adjacency_memory_stats(self) -> dict[str, Any]:
        """Return exact byte footprint and edge counts for cached integer adjacencies."""
        entries: dict[str, dict[str, int]] = {}
        total_bytes = 0
        for (snap_id, q, cat, exc_na), adj in sorted(self._adj_cache.items()):
            b = adj.memory_bytes()
            total_bytes += b
            entries[f"{snap_id}:{q}:{cat}:excl_na={exc_na}"] = {
                "col1_nodes": len(adj.adj),
                "unique_edges": adj.edge_count,
                "bytes": b,
            }
        return {"total_bytes": total_bytes, "tables": entries}

    def _resolve_modifier_decision(
        self,
        rule: PTPRule,
        line_1: CanonicalClaimLine,
        line_2: CanonicalClaimLine,
        mods_1: tuple[str, ...],
        mods_2: tuple[str, ...],
        bypass_validator: BypassValidator | None,
    ) -> tuple[PTPOutcome, ModifierBypassStatus, str, tuple[str, ...]]:
        if rule.modifier_indicator == "9":
            return ("NOT_APPLICABLE", "EDIT_NOT_APPLICABLE", "PTP_MOD_IND_9_NOT_APPLICABLE", ())

        if rule.modifier_indicator == "0":
            return ("PTP_CONFLICT", "MODIFIER_NOT_ALLOWED", "PTP_MOD_IND_0_NO_BYPASS_ALLOWED", ())

        # modifier_indicator == "1": check NCCI-associated modifiers (prioritize Column 2, also inspect Column 1)
        all_mods_ordered: list[str] = list(mods_2)
        for m in mods_1:
            if m not in all_mods_ordered:
                all_mods_ordered.append(m)

        if not all_mods_ordered:
            return ("PTP_CONFLICT", "NO_APPLICABLE_MODIFIER", "PTP_MOD_IND_1_MISSING_MODIFIER", ())

        ncci_mods = tuple(m for m in all_mods_ordered if m in NCCI_ASSOCIATED_MODIFIERS)
        if not ncci_mods:
            return (
                "PTP_CONFLICT",
                "INVALID_OR_UNSUPPORTED_MODIFIER",
                "PTP_MOD_IND_1_UNSUPPORTED_MODIFIER",
                (),
            )

        if bypass_validator is not None:
            is_valid = bool(bypass_validator(rule, line_1, line_2, ncci_mods))
            if is_valid:
                return ("BYPASSED_CONFLICT", "VALIDATED_BYPASS", "PTP_MOD_IND_1_VALIDATED_BYPASS", ncci_mods)
            return (
                "PTP_CONFLICT",
                "INVALID_OR_UNSUPPORTED_MODIFIER",
                "PTP_MOD_IND_1_BYPASS_REJECTED_BY_VALIDATOR",
                ncci_mods,
            )

        # Without clinical/documentation validation, never silently accept a modifier string as bypassed
        return (
            "NEEDS_MODIFIER_VALIDATION",
            "POTENTIAL_BYPASS_UNVERIFIED",
            "PTP_MOD_IND_1_NEEDS_DOCUMENTATION_VALIDATION",
            ncci_mods,
        )

    def evaluate_claim(
        self,
        claim_lines: Sequence[CanonicalClaimLine],
        resolution: QuarterResolution,
        category: PTPSetting,
        *,
        allow_simulation: bool = False,
        include_not_applicable: bool = False,
        bypass_validator: BypassValidator | None = None,
    ) -> ClaimPTPReport:
        """Evaluate all claim lines from one claim against the resolved quarterly PTP release."""
        if category not in VALID_PTP_SETTINGS:
            raise ValueError(f"Invalid PTP category: {category!r} (expected one of {sorted(VALID_PTP_SETTINGS)})")

        if resolution.is_simulated and not allow_simulation:
            raise ValueError(
                f"Simulated QuarterResolution ({resolution.selected_quarter} for DOS "
                f"{resolution.date_of_service}) rejected. Pass allow_simulation=True explicitly "
                "to evaluate under SIMULATION mode."
            )

        # Ensure target quarter exists in repository (never silently falls back!)
        quarter = resolution.selected_quarter
        dos = resolution.date_of_service

        claim_ids = {ln.claim_id for ln in claim_lines if ln.claim_id}
        if len(claim_ids) > 1:
            raise ValueError(
                f"evaluate_claim expects lines from a single claim, got multiple claim_ids: {sorted(claim_ids)}"
            )
        claim_id = next(iter(claim_ids), None)

        # Group lines with non-empty procedure codes by normalized code
        lines_by_code: dict[str, list[tuple[CanonicalClaimLine, tuple[str, ...]]]] = defaultdict(list)
        skipped_missing_code = 0
        evaluated_lines = 0
        for ln in claim_lines:
            code = ln.procedure_code.strip().upper() if ln.procedure_code else None
            if not code:
                skipped_missing_code += 1
                continue
            evaluated_lines += 1
            lines_by_code[code].append((ln, _extract_modifiers(ln)))

        if evaluated_lines < 2:
            # Ensure missing quarter still raises KeyError even for 0/1-line claims
            self._repository.get_ptp_history(quarter, category, "00000", "00000")
            return ClaimPTPReport(
                claim_id=claim_id,
                selected_quarter=quarter,
                date_of_service=dos,
                category=category,
                resolution_mode=resolution.mode,
                is_simulated=resolution.is_simulated,
                evaluated_line_count=evaluated_lines,
                skipped_missing_code_count=skipped_missing_code,
                results=(),
                limitation_note=resolution.limitation_note,
            )

        # Fast path: use snapshot-bound integer-keyed adjacency + integer span filtering
        exclude_na = not include_not_applicable
        int_ctx = self._get_int_adjacency(quarter, category, exclude_not_applicable=exclude_na)
        unique_codes = tuple(lines_by_code.keys())

        results: list[PTPEvaluationResult] = []

        if int_ctx is not None:
            table, adj_obj = int_ctx
            code_to_id: dict[str, int] = table.code_to_id
            adj_map: dict[int, frozenset[int]] = adj_obj.adj
            sorted_keys: np.ndarray = table.sorted_keys
            eff_arr: np.ndarray = table.eff_dates
            del_arr: np.ndarray = table.del_dates
            mod_arr: np.ndarray = table.mod_indicators
            id_to_code: tuple[str, ...] = table.id_to_code

            # Map only codes present in this claim that exist in the table's dictionary
            present_ids: list[int] = []
            id_to_claim_code: dict[int, str] = {}
            for code in unique_codes:
                cid = code_to_id.get(code)
                if cid is not None:
                    present_ids.append(cid)
                    id_to_claim_code[cid] = code

            if len(present_ids) < 2 and not any(len(v) >= 2 for v in lines_by_code.values()):
                return ClaimPTPReport(
                    claim_id=claim_id,
                    selected_quarter=quarter,
                    date_of_service=dos,
                    category=category,
                    resolution_mode=resolution.mode,
                    is_simulated=resolution.is_simulated,
                    evaluated_line_count=evaluated_lines,
                    skipped_missing_code_count=skipped_missing_code,
                    results=(),
                    limitation_note=resolution.limitation_note,
                )

            present_id_set = set(present_ids)
            candidate_int_pairs: list[tuple[int, int]] = []
            for c1_id in present_ids:
                targets = adj_map.get(c1_id)
                if not targets:
                    continue
                matched_c2 = targets & present_id_set
                for c2_id in matched_c2:
                    candidate_int_pairs.append((c1_id, c2_id))

            if not candidate_int_pairs:
                return ClaimPTPReport(
                    claim_id=claim_id,
                    selected_quarter=quarter,
                    date_of_service=dos,
                    category=category,
                    resolution_mode=resolution.mode,
                    is_simulated=resolution.is_simulated,
                    evaluated_line_count=evaluated_lines,
                    skipped_missing_code_count=skipped_missing_code,
                    results=(),
                    limitation_note=resolution.limitation_note,
                )

            is_sim = resolution.is_simulated
            dos_int = 0 if is_sim else parse_date_to_yyyymmdd(dos, sentinel=-1, field_name="service_date")
            # Preserve deterministic sorted (col1_str, col2_str) output ordering
            candidate_int_pairs.sort(key=lambda p: (id_to_claim_code[p[0]], id_to_claim_code[p[1]]))

            for c1_id, c2_id in candidate_int_pairs:
                key = pack_pair_key(c1_id, c2_id)
                lo = int(np.searchsorted(sorted_keys, key, side="left"))
                hi = int(np.searchsorted(sorted_keys, key, side="right"))
                if lo >= hi:
                    continue

                # Filter & deduplicate native CMS duplicate spans using pure integers
                # BEFORE materializing any PTPRule object!
                seen_int_spans: set[tuple[int, int, int]] | None = None
                surviving_positions: list[int] = []
                for pos in range(lo, hi):
                    eff_int = int(eff_arr[pos])
                    del_int = int(del_arr[pos])
                    mod_int = int(mod_arr[pos])
                    if is_sim:
                        if exclude_na:
                            if del_int != DEL_ACTIVE_SENTINEL or mod_int == 9:
                                continue
                        else:
                            if del_int != DEL_ACTIVE_SENTINEL and mod_int != 9:
                                continue
                    else:
                        if not is_span_effective_int(
                            eff_int,
                            del_int,
                            mod_int,
                            dos_int,
                            exclude_not_applicable=exclude_na,
                        ):
                            continue
                    if hi - lo > 1:
                        span_sig = (eff_int, del_int, mod_int)
                        if seen_int_spans is None:
                            seen_int_spans = {span_sig}
                        elif span_sig in seen_int_spans:
                            continue
                        else:
                            seen_int_spans.add(span_sig)
                    surviving_positions.append(pos)

                if not surviving_positions:
                    continue

                c1 = id_to_code[c1_id]
                c2 = id_to_code[c2_id]
                col1_entries = lines_by_code[c1]
                col2_entries = lines_by_code[c2]

                for pos in surviving_positions:
                    rule = table.build_rule(pos)
                    rule_id = _build_rule_id(rule)
                    for line_1, mods_1 in col1_entries:
                        for line_2, mods_2 in col2_entries:
                            # A single claim line cannot conflict with itself
                            if line_1.claim_line_id == line_2.claim_line_id:
                                continue
                            outcome, bypass_status, reason_code, matched_mods = (
                                self._resolve_modifier_decision(
                                    rule, line_1, line_2, mods_1, mods_2, bypass_validator
                                )
                            )
                            results.append(
                                PTPEvaluationResult(
                                    claim_id=claim_id,
                                    column_1_line_id=line_1.claim_line_id,
                                    column_2_line_id=line_2.claim_line_id,
                                    column_1_code=c1,
                                    column_2_code=c2,
                                    rule_id=rule_id,
                                    modifier_indicator=rule.modifier_indicator,
                                    date_of_service=dos,
                                    selected_quarter=quarter,
                                    category=category,
                                    outcome=outcome,
                                    bypass_status=bypass_status,
                                    reason_code=reason_code,
                                    column_1_modifiers=mods_1,
                                    column_2_modifiers=mods_2,
                                    matched_ncci_modifiers=matched_mods,
                                    rule_effective_date=rule.effective_date,
                                    rule_deletion_date=rule.deletion_date,
                                    rule_rationale=rule.ptp_edit_rationale,
                                    source_filename=rule.source_filename,
                                    source_sha256=rule.source_sha256,
                                    resolution_mode=resolution.mode,
                                    is_simulated=resolution.is_simulated,
                                    limitation_note=resolution.limitation_note,
                                )
                            )
        else:
            # Fallback for lightweight mock repositories without compact NumPy tables
            candidate_pairs: list[tuple[str, str]] = [
                (c1, c2) for c1 in unique_codes for c2 in unique_codes
            ]
            for c1, c2 in sorted(candidate_pairs):
                if resolution.is_simulated:
                    raw_hist = self._repository.get_ptp_history(quarter, category, c1, c2)
                    if exclude_na:
                        applicable_raw = tuple(
                            r for r in raw_hist if r.deletion_date is None and r.modifier_indicator != "9"
                        )
                    else:
                        applicable_raw = tuple(
                            r for r in raw_hist if r.deletion_date is None or r.modifier_indicator == "9"
                        )
                else:
                    applicable_raw = self._repository.get_applicable_ptp_rules(
                        quarter,
                        category,
                        c1,
                        c2,
                        dos,
                        exclude_not_applicable=exclude_na,
                    )

                if not applicable_raw:
                    continue

                applicable_rules = _dedupe_rules(applicable_raw)
                col1_entries = lines_by_code[c1]
                col2_entries = lines_by_code[c2]

                for rule in applicable_rules:
                    rule_id = _build_rule_id(rule)
                    for line_1, mods_1 in col1_entries:
                        for line_2, mods_2 in col2_entries:
                            if line_1.claim_line_id == line_2.claim_line_id:
                                continue
                            outcome, bypass_status, reason_code, matched_mods = (
                                self._resolve_modifier_decision(
                                    rule, line_1, line_2, mods_1, mods_2, bypass_validator
                                )
                            )
                            results.append(
                                PTPEvaluationResult(
                                    claim_id=claim_id,
                                    column_1_line_id=line_1.claim_line_id,
                                    column_2_line_id=line_2.claim_line_id,
                                    column_1_code=c1,
                                    column_2_code=c2,
                                    rule_id=rule_id,
                                    modifier_indicator=rule.modifier_indicator,
                                    date_of_service=dos,
                                    selected_quarter=quarter,
                                    category=category,
                                    outcome=outcome,
                                    bypass_status=bypass_status,
                                    reason_code=reason_code,
                                    column_1_modifiers=mods_1,
                                    column_2_modifiers=mods_2,
                                    matched_ncci_modifiers=matched_mods,
                                    rule_effective_date=rule.effective_date,
                                    rule_deletion_date=rule.deletion_date,
                                    rule_rationale=rule.ptp_edit_rationale,
                                    source_filename=rule.source_filename,
                                    source_sha256=rule.source_sha256,
                                    resolution_mode=resolution.mode,
                                    is_simulated=resolution.is_simulated,
                                    limitation_note=resolution.limitation_note,
                                )
                            )

        return ClaimPTPReport(
            claim_id=claim_id,
            selected_quarter=quarter,
            date_of_service=dos,
            category=category,
            resolution_mode=resolution.mode,
            is_simulated=resolution.is_simulated,
            evaluated_line_count=evaluated_lines,
            skipped_missing_code_count=skipped_missing_code,
            results=tuple(results),
            limitation_note=resolution.limitation_note,
        )
