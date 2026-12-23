"""FastAPI dependency injection helpers for runtime rule services.

State is stored on `app.state` rather than module-level globals so tests can
inject isolated mock repositories and reload factories without touching disk
or reloading 9M+ CMS PTP rows.
"""

from __future__ import annotations

from typing import Callable

from fastapi import Depends, HTTPException, Request, status

from backend.services.custom_rule_overlay import CustomRuleOverlayManager
from backend.services.custom_rule_store import CustomRuleStore
from backend.services.nl_rule_parser import NLRuleParser
from backend.services.rule_hot_reload import EngineRuntimeBundle, RuleHotReloadManager
from backend.services.rule_repository import RuleRepository

RepositoryFactory = Callable[[], RuleRepository]


def default_repository_factory() -> RuleRepository:
    """Load the official processed CMS rule tables into a fresh RuleRepository."""
    repo = RuleRepository()
    repo.load_all()
    return repo


def get_hot_reload_manager(request: Request) -> RuleHotReloadManager:
    """Return the active RuleHotReloadManager or raise HTTP 503 if unavailable."""
    manager: RuleHotReloadManager | None = getattr(request.app.state, "hot_reload_manager", None)
    if manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rules engine runtime bundle is not currently available.",
        )
    return manager


def get_active_bundle(
    manager: RuleHotReloadManager = Depends(get_hot_reload_manager),
) -> EngineRuntimeBundle:
    """Return a lock-free reference to the active immutable EngineRuntimeBundle."""
    return manager.acquire_active_bundle()


def get_repository_factory(request: Request) -> RepositoryFactory:
    """Return the configured repository loader factory for rule hot reloads."""
    factory: RepositoryFactory | None = getattr(request.app.state, "repository_factory", None)
    if factory is None:
        return default_repository_factory
    return factory


def get_custom_rule_store(request: Request) -> CustomRuleStore:
    """Return the shared CustomRuleStore or raise HTTP 503 if unavailable."""
    store: CustomRuleStore | None = getattr(request.app.state, "custom_rule_store", None)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Custom rule store is not currently available.",
        )
    return store


def get_custom_rule_parser(request: Request) -> NLRuleParser:
    """Return the shared deterministic NLRuleParser."""
    parser: NLRuleParser | None = getattr(request.app.state, "custom_rule_parser", None)
    if parser is None:
        parser = NLRuleParser()
        request.app.state.custom_rule_parser = parser
    return parser


def get_custom_rule_overlay_manager(request: Request) -> CustomRuleOverlayManager:
    """Return the shared CustomRuleOverlayManager or raise HTTP 503 if unavailable."""
    mgr: CustomRuleOverlayManager | None = getattr(
        request.app.state, "custom_rule_overlay_manager", None
    )
    if mgr is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Custom rule overlay manager is not currently available.",
        )
    return mgr
