"""Zero-downtime atomic quarterly rule snapshot hot-reload manager (Stage 7).

Provides:
- Immutable EngineRuntimeBundle coupling one loaded RuleRepository snapshot with
  its QuarterResolver, PTPEvaluator, MUEEvaluator, ExplanationBuilder, and
  ClaimProcessingPipeline.
- Off-path load + completeness validation before activation (never exposes
  partially loaded PTP/MUE tables).
- Atomic single-reference swap with zero per-line or per-claim locking.
- Pinned bundle acquisition for single claims and entire batches so concurrent
  reloads never produce mixed-version results within an in-flight batch.
- Safe concurrent reload guard (rejects or serializes overlapping reloads) and
  structured ReloadEvent audit history.

Does NOT modify Stages 1-6, datasets, manifests, FastAPI, or frontend code.
"""

from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterator, Literal, Sequence

from backend.models.claim_schema import CanonicalClaimLine
from backend.models.rule_models import MUESetting, RuleVersionSnapshot
from backend.services.claim_pipeline import (
    BatchProcessingResult,
    ClaimProcessingPipeline,
    ClaimProcessingResult,
)
from backend.services.explanation_builder import ExplanationBuilder
from backend.services.mue_evaluator import MUEEvaluator
from backend.services.ptp_evaluator import BypassValidator, PTPEvaluator
from backend.services.quarter_resolver import QuarterResolver
from backend.services.rule_repository import RuleRepository

ReloadStatus = Literal["SUCCEEDED", "FAILED", "REJECTED_CONCURRENT"]

RepositoryFactory = Callable[[], RuleRepository]
RepositoryValidator = Callable[[RuleRepository], None]


@dataclass(frozen=True, slots=True)
class EngineRuntimeBundle:
    """Immutable snapshot-pinned runtime bundle serving claims without per-line locks."""

    snapshot_id: str
    activated_at_utc: str
    repository: RuleRepository
    snapshot: RuleVersionSnapshot
    quarter_resolver: QuarterResolver
    ptp_evaluator: PTPEvaluator
    mue_evaluator: MUEEvaluator
    explanation_builder: ExplanationBuilder
    pipeline: ClaimProcessingPipeline


@dataclass(frozen=True, slots=True)
class ReloadEvent:
    """Immutable audit record capturing the outcome of one hot-reload attempt."""

    attempt_id: str
    timestamp_utc: str
    status: ReloadStatus
    previous_snapshot_id: str | None
    new_snapshot_id: str | None
    quarters: tuple[str, ...]
    versions: dict[str, str | None]
    duration_ms: float
    error_detail: str | None = None


def _build_bundle(repository: RuleRepository) -> EngineRuntimeBundle:
    snap = repository.snapshot
    resolver = QuarterResolver(repository)
    ptp_ev = PTPEvaluator(repository)
    mue_ev = MUEEvaluator(repository)
    exp_builder = ExplanationBuilder()
    pipeline = ClaimProcessingPipeline(
        repository=repository,
        quarter_resolver=resolver,
        ptp_evaluator=ptp_ev,
        mue_evaluator=mue_ev,
        explanation_builder=exp_builder,
    )
    return EngineRuntimeBundle(
        snapshot_id=snap.snapshot_id,
        activated_at_utc=datetime.now(timezone.utc).isoformat(),
        repository=repository,
        snapshot=snap,
        quarter_resolver=resolver,
        ptp_evaluator=ptp_ev,
        mue_evaluator=mue_ev,
        explanation_builder=exp_builder,
        pipeline=pipeline,
    )


def _extract_versions(snap: RuleVersionSnapshot) -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for (q, cat), meta in sorted(snap.ptp_metadata.items()):
        versions[f"ptp:{q}:{cat}"] = meta.version
    for (q, cat), meta in sorted(snap.mue_metadata.items()):
        versions[f"mue:{q}:{cat}"] = meta.version
    return versions


def _default_validate_repository(repository: RuleRepository) -> None:
    """Validate that a candidate repository snapshot is complete and internally consistent."""
    if not repository.is_loaded:
        raise ValueError("Candidate RuleRepository is not loaded (is_loaded=False).")

    snap = repository.snapshot
    if not snap.quarter_windows:
        raise ValueError(f"Snapshot {snap.snapshot_id!r} defines no quarter_windows.")

    for quarter in snap.loaded_quarters:
        ptp_entries = [m for (q, _c), m in snap.ptp_metadata.items() if q == quarter]
        mue_entries = [m for (q, _c), m in snap.mue_metadata.items() if q == quarter]
        if not ptp_entries:
            raise ValueError(
                f"Incomplete snapshot {snap.snapshot_id!r}: quarter {quarter!r} is missing PTP tables."
            )
        if not mue_entries:
            raise ValueError(
                f"Incomplete snapshot {snap.snapshot_id!r}: quarter {quarter!r} is missing MUE tables."
            )
        for m in ptp_entries + mue_entries:
            if m.completeness_status != "complete":
                raise ValueError(
                    f"Incomplete table in snapshot {snap.snapshot_id!r}: "
                    f"{m.rule_type}/{m.quarter}/{m.category} has status={m.completeness_status!r}."
                )
            if m.row_count <= 0:
                raise ValueError(
                    f"Empty table in snapshot {snap.snapshot_id!r}: "
                    f"{m.rule_type}/{m.quarter}/{m.category} has row_count={m.row_count}."
                )


class RuleHotReloadManager:
    """Thread-safe atomic snapshot manager supporting zero-downtime rule reloads."""

    def __init__(
        self,
        initial_repository: RuleRepository,
        *,
        validator: RepositoryValidator | None = None,
    ) -> None:
        _default_validate_repository(initial_repository)
        if validator is not None:
            validator(initial_repository)

        self._validator = validator
        self._reload_lock = threading.Lock()
        self._history_lock = threading.Lock()
        self._active_bundle: EngineRuntimeBundle = _build_bundle(initial_repository)
        self._history: list[ReloadEvent] = []

    def acquire_active_bundle(self) -> EngineRuntimeBundle:
        """Lock-free atomic read of the currently active immutable runtime bundle."""
        return self._active_bundle

    @contextmanager
    def pin_bundle(self) -> Iterator[EngineRuntimeBundle]:
        """Pin the active immutable bundle for the duration of a claim or batch."""
        bundle = self._active_bundle
        yield bundle

    @property
    def active_snapshot(self) -> RuleVersionSnapshot:
        return self._active_bundle.snapshot

    @property
    def active_snapshot_id(self) -> str:
        return self._active_bundle.snapshot_id

    @property
    def reload_history(self) -> tuple[ReloadEvent, ...]:
        with self._history_lock:
            return tuple(self._history)

    def _record_event(self, event: ReloadEvent) -> ReloadEvent:
        with self._history_lock:
            self._history.append(event)
        return event

    def reload(
        self,
        repository_factory: RepositoryFactory,
        *,
        blocking: bool = False,
        raise_on_error: bool = False,
    ) -> ReloadEvent:
        """Build, validate, and atomically activate a new RuleRepository snapshot.

        - If another reload is already running and blocking=False, records and
          returns a REJECTED_CONCURRENT event without touching active state.
        - If loading or validation fails, preserves the previous active bundle
          verbatim, records a FAILED event, and raises only if raise_on_error=True.
        - On success, swaps self._active_bundle in a single atomic reference write.
        """
        attempt_id = f"reload_{uuid.uuid4().hex[:12]}"
        t0 = time.perf_counter()

        acquired = self._reload_lock.acquire(blocking=blocking)
        if not acquired:
            prev_snap = self._active_bundle.snapshot
            return self._record_event(
                ReloadEvent(
                    attempt_id=attempt_id,
                    timestamp_utc=datetime.now(timezone.utc).isoformat(),
                    status="REJECTED_CONCURRENT",
                    previous_snapshot_id=prev_snap.snapshot_id,
                    new_snapshot_id=None,
                    quarters=prev_snap.loaded_quarters,
                    versions=_extract_versions(prev_snap),
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    error_detail="Another rule reload is already in progress.",
                )
            )

        prev_bundle = self._active_bundle
        try:
            candidate_repo = repository_factory()
            _default_validate_repository(candidate_repo)
            if self._validator is not None:
                self._validator(candidate_repo)

            new_bundle = _build_bundle(candidate_repo)
            # Single atomic Python reference swap — readers see strictly old OR strictly new bundle
            self._active_bundle = new_bundle
            snap = new_bundle.snapshot
            return self._record_event(
                ReloadEvent(
                    attempt_id=attempt_id,
                    timestamp_utc=datetime.now(timezone.utc).isoformat(),
                    status="SUCCEEDED",
                    previous_snapshot_id=prev_bundle.snapshot_id,
                    new_snapshot_id=new_bundle.snapshot_id,
                    quarters=snap.loaded_quarters,
                    versions=_extract_versions(snap),
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    error_detail=None,
                )
            )
        except Exception as exc:
            event = self._record_event(
                ReloadEvent(
                    attempt_id=attempt_id,
                    timestamp_utc=datetime.now(timezone.utc).isoformat(),
                    status="FAILED",
                    previous_snapshot_id=prev_bundle.snapshot_id,
                    new_snapshot_id=None,
                    quarters=prev_bundle.snapshot.loaded_quarters,
                    versions=_extract_versions(prev_bundle.snapshot),
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    error_detail=f"{type(exc).__name__}: {exc}",
                )
            )
            if raise_on_error:
                raise
            return event
        finally:
            self._reload_lock.release()

    def process_claim(
        self,
        claim_lines: Sequence[CanonicalClaimLine],
        category: MUESetting,
        *,
        simulation_quarter: str | None = None,
        include_not_applicable: bool = False,
        bypass_validator: BypassValidator | None = None,
    ) -> ClaimProcessingResult:
        """Pin the active bundle once and process one claim."""
        bundle = self._active_bundle
        return bundle.pipeline.process_claim(
            claim_lines,
            category,
            simulation_quarter=simulation_quarter,
            include_not_applicable=include_not_applicable,
            bypass_validator=bypass_validator,
        )

    def process_batch(
        self,
        claims: Sequence[Sequence[CanonicalClaimLine]],
        category: MUESetting,
        *,
        simulation_quarter: str | None = None,
        include_not_applicable: bool = False,
        bypass_validator: BypassValidator | None = None,
    ) -> BatchProcessingResult:
        """Pin ONE bundle for the entire batch lifetime (immune to concurrent reloads)."""
        bundle = self._active_bundle
        return bundle.pipeline.process_batch(
            claims,
            category,
            simulation_quarter=simulation_quarter,
            include_not_applicable=include_not_applicable,
            bypass_validator=bypass_validator,
        )
