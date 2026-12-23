"""Date-of-service (DOS) quarter resolver for PS3 High-Throughput Rules Engine.

Provides strict DOS-based quarterly rule selection and a separate, explicit
simulation mode. Reuses Stage 1 RuleVersionSnapshot / RuleRepository without
modifying them.

NOTE: Does NOT implement PTP/MUE rule evaluation, modifier bypass logic,
hot reload, API endpoints, or explanation formatting.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from backend.models.rule_models import RuleVersionSnapshot
from backend.services.rule_repository import RuleRepository

ResolutionMode = Literal["STRICT", "SIMULATION"]

_STRICT_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_CACHE_MAXSIZE: int = 4096


class QuarterResolutionError(LookupError):
    """Base exception raised when a quarterly rule release cannot be resolved."""


class UnsupportedServiceDateError(QuarterResolutionError):
    """Raised in STRICT mode when DOS falls outside all available release windows."""


class MissingQuarterReleaseError(QuarterResolutionError):
    """Raised when a target quarter is missing from the loaded RuleVersionSnapshot."""


@dataclass(frozen=True, slots=True)
class QuarterResolution:
    """Immutable result describing which CMS quarterly rule release applies to a DOS."""

    date_of_service: str
    selected_quarter: str
    mode: ResolutionMode
    is_simulated: bool
    release_window_start: str
    release_window_end_exclusive: str
    snapshot_id: str
    calendar_quarter_of_dos: str
    limitation_note: str | None = None


def _parse_strict_date(value: date | str) -> date:
    """Strictly parse a Python date or YYYY-MM-DD ISO string (rejects datetime, bool, int, etc.)."""
    if isinstance(value, datetime):
        raise TypeError(
            f"Expected date or ISO 'YYYY-MM-DD' string, got datetime ({value!r}). "
            "Pass value.date() explicitly to avoid timezone ambiguity."
        )
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        if not _STRICT_ISO_DATE_RE.match(value):
            raise ValueError(
                f"Invalid ISO date string: {value!r} (expected strict 'YYYY-MM-DD' format)"
            )
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"Invalid calendar date: {value!r}") from exc
    raise TypeError(
        f"Expected date or ISO 'YYYY-MM-DD' string, got {type(value).__name__} ({value!r})"
    )


def _calendar_quarter(d: date) -> str:
    q = (d.month - 1) // 3 + 1
    return f"{d.year}_Q{q}"


class QuarterResolver:
    """Resolves the applicable CMS NCCI quarterly release for a claim Date of Service."""

    def __init__(
        self,
        source: RuleRepository | RuleVersionSnapshot,
        *,
        cache_maxsize: int = DEFAULT_CACHE_MAXSIZE,
    ) -> None:
        if isinstance(cache_maxsize, bool) or not isinstance(cache_maxsize, int) or cache_maxsize < 0:
            raise ValueError(f"cache_maxsize must be a non-negative int, got {cache_maxsize!r}")
        self._source = source
        self._cache_maxsize = cache_maxsize
        self._cache_lock = threading.Lock()
        # Immutable-read / copy-free bounded dict swapped cleanly on eviction or snapshot change
        self._cache: dict[tuple[str, str, str | date, str | None], QuarterResolution] = {}
        self._cached_snapshot_id: str | None = None
        self._hits = 0
        self._misses = 0

    @property
    def snapshot(self) -> RuleVersionSnapshot:
        if isinstance(self._source, RuleVersionSnapshot):
            return self._source
        return self._source.snapshot

    def clear_cache(self) -> None:
        """Deterministically clear the DOS resolution cache."""
        with self._cache_lock:
            self._cache = {}
            self._hits = 0
            self._misses = 0

    def cache_stats(self) -> dict[str, int | str | None]:
        """Return cache telemetry for testing and monitoring."""
        return {
            "hits": self._hits,
            "misses": self._misses,
            "size": len(self._cache),
            "maxsize": self._cache_maxsize,
            "snapshot_id": self._cached_snapshot_id,
        }

    def _evict_if_snapshot_changed(self, snapshot_id: str) -> None:
        if self._cached_snapshot_id != snapshot_id:
            with self._cache_lock:
                if self._cached_snapshot_id != snapshot_id:
                    self._cache = {}
                    self._cached_snapshot_id = snapshot_id

    def _store_cached(
        self,
        key: tuple[str, str, str | date, str | None],
        result: QuarterResolution,
    ) -> None:
        if self._cache_maxsize <= 0:
            return
        with self._cache_lock:
            if self._cached_snapshot_id != result.snapshot_id:
                self._cache = {}
                self._cached_snapshot_id = result.snapshot_id
            if len(self._cache) >= self._cache_maxsize and key not in self._cache:
                # Bounded FIFO eviction (dict preserves insertion order in Python 3.7+)
                oldest_key = next(iter(self._cache))
                del self._cache[oldest_key]
            self._cache[key] = result

    def _verify_quarter_loaded(self, snap: RuleVersionSnapshot, quarter: str) -> tuple[str, str]:
        if quarter not in snap.quarter_windows:
            raise MissingQuarterReleaseError(
                f"Quarter release {quarter!r} is not configured in snapshot {snap.snapshot_id!r}. "
                f"Loaded quarters: {list(snap.loaded_quarters)}."
            )
        has_ptp = any(q == quarter for q, _cat in snap.ptp_metadata)
        has_mue = any(q == quarter for q, _cat in snap.mue_metadata)
        if not has_ptp or not has_mue:
            raise MissingQuarterReleaseError(
                f"Quarter release {quarter!r} is incomplete in snapshot {snap.snapshot_id!r} "
                f"(has_ptp={has_ptp}, has_mue={has_mue})."
            )
        return snap.quarter_windows[quarter]

    def resolve(self, service_date: date | str) -> QuarterResolution:
        """Strictly resolve the rule quarter matching service_date (never falls back to simulation)."""
        snap = self.snapshot
        self._evict_if_snapshot_changed(snap.snapshot_id)

        # Lock-free cache hit only for exact hashable str / date (never datetime subclass!)
        cache_key: tuple[str, str, str | date, str | None] | None = None
        if self._cache_maxsize > 0 and (type(service_date) is str or type(service_date) is date):
            cache_key = (snap.snapshot_id, "STRICT", service_date, None)
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._hits += 1
                return cached

        # Strict validation runs uncached on misses and on all invalid inputs (never caches errors)
        self._misses += 1
        dos = _parse_strict_date(service_date)
        dos_iso = dos.isoformat()
        cal_q = _calendar_quarter(dos)

        matched_quarter: str | None = None
        for quarter, (start_inc, end_exc) in sorted(snap.quarter_windows.items()):
            if start_inc <= dos_iso < end_exc:
                matched_quarter = quarter
                break

        if matched_quarter is None:
            hist_hint = ""
            if 2008 <= dos.year <= 2010:
                hist_hint = (
                    " Historical 2008_Q1..2010_Q4 CMS NCCI rule tables are not publicly "
                    "published and cannot be substituted with 2026/2027 releases."
                )
            raise UnsupportedServiceDateError(
                f"No CMS quarterly rule release available for DOS {dos_iso} "
                f"(calendar quarter {cal_q}). Available quarters: {list(snap.loaded_quarters)}."
                f"{hist_hint} Strict mode never falls back to another quarter or simulation mode."
            )

        start_inc, end_exc = self._verify_quarter_loaded(snap, matched_quarter)
        result = QuarterResolution(
            date_of_service=dos_iso,
            selected_quarter=matched_quarter,
            mode="STRICT",
            is_simulated=False,
            release_window_start=start_inc,
            release_window_end_exclusive=end_exc,
            snapshot_id=snap.snapshot_id,
            calendar_quarter_of_dos=cal_q,
            limitation_note=None,
        )
        if cache_key is not None:
            self._store_cached(cache_key, result)
        return result

    def resolve_simulation(
        self,
        service_date: date | str,
        simulation_quarter: str,
    ) -> QuarterResolution:
        """Explicitly select a loaded release for benchmarking/simulation.

        Preserves the claim's actual Date of Service verbatim and marks the result
        as SIMULATION so it is never misrepresented as historically accurate CMS
        adjudication.
        """
        snap = self.snapshot
        self._evict_if_snapshot_changed(snap.snapshot_id)

        cache_key: tuple[str, str, str | date, str | None] | None = None
        if (
            self._cache_maxsize > 0
            and (type(service_date) is str or type(service_date) is date)
            and type(simulation_quarter) is str
            and simulation_quarter
        ):
            cache_key = (snap.snapshot_id, "SIMULATION", service_date, simulation_quarter)
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._hits += 1
                return cached

        self._misses += 1
        dos = _parse_strict_date(service_date)
        dos_iso = dos.isoformat()
        cal_q = _calendar_quarter(dos)

        if not isinstance(simulation_quarter, str) or not simulation_quarter.strip():
            raise ValueError("simulation_quarter must be explicitly supplied as a non-empty string")
        target_q = simulation_quarter.strip()

        start_inc, end_exc = self._verify_quarter_loaded(snap, target_q)

        if start_inc <= dos_iso < end_exc:
            note = (
                f"SIMULATION MODE explicitly requested with quarter {target_q}, which also "
                f"matches DOS {dos_iso} calendar window. Tagged SIMULATION for auditability."
            )
        else:
            note = (
                f"SIMULATION ONLY — NOT historically accurate CMS adjudication. "
                f"Actual DOS {dos_iso} ({cal_q}) is outside {target_q} window "
                f"[{start_inc}, {end_exc})."
            )

        result = QuarterResolution(
            date_of_service=dos_iso,
            selected_quarter=target_q,
            mode="SIMULATION",
            is_simulated=True,
            release_window_start=start_inc,
            release_window_end_exclusive=end_exc,
            snapshot_id=snap.snapshot_id,
            calendar_quarter_of_dos=cal_q,
            limitation_note=note,
        )
        if cache_key is not None:
            self._store_cached(cache_key, result)
        return result
