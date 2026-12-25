"""FastAPI application entrypoint for the EXL PS3 High-Throughput Rules Engine."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator, Callable, Sequence

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.dependencies import default_repository_factory
from backend.app.routes import claims, custom_rules, rules
from backend.app.schemas import HealthResponse
from backend.services.custom_rule_overlay import CustomRuleOverlayManager
from backend.services.custom_rule_store import CustomRuleStore
from backend.services.nl_rule_parser import NLRuleParser
from backend.services.rule_hot_reload import RuleHotReloadManager
from backend.services.rule_repository import RuleRepository

logger = logging.getLogger(__name__)

_DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
)


def _resolve_cors_origins(explicit_origins: Sequence[str] | None) -> list[str]:
    if explicit_origins is not None:
        return [o.strip().rstrip("/") for o in explicit_origins if o.strip() and o.strip() != "*"]
    env_val = os.getenv("ALLOWED_ORIGINS") or os.getenv("EXL_CORS_ORIGINS") or ""
    if not env_val.strip():
        return list(_DEFAULT_CORS_ORIGINS)
    return [o.strip().rstrip("/") for o in env_val.split(",") if o.strip() and o.strip() != "*"]


def create_app(
    *,
    initial_repository: RuleRepository | None = None,
    repository_factory: Callable[[], RuleRepository] | None = None,
    preload_on_startup: bool = True,
    cors_origins: Sequence[str] | None = None,
    custom_rule_store: CustomRuleStore | None = None,
    custom_rule_db_path: str | None = None,
    custom_rule_overlay_manager: CustomRuleOverlayManager | None = None,
) -> FastAPI:
    """Construct a configured FastAPI application with injected runtime services."""
    factory = repository_factory or default_repository_factory

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.repository_factory = factory
        if initial_repository is not None:
            application.state.hot_reload_manager = RuleHotReloadManager(initial_repository)
        elif preload_on_startup:
            try:
                repo = factory()
                application.state.hot_reload_manager = RuleHotReloadManager(repo)
            except Exception:
                logger.exception("Failed to preload initial rule snapshot on startup.")
                application.state.hot_reload_manager = None
        else:
            application.state.hot_reload_manager = None

        if custom_rule_store is not None:
            store = custom_rule_store
        else:
            store = getattr(application.state, "custom_rule_store", None)
            if store is None:
                store = CustomRuleStore(custom_rule_db_path)
        application.state.custom_rule_store = store
        application.state.custom_rule_parser = getattr(
            application.state, "custom_rule_parser", NLRuleParser()
        )
        if custom_rule_overlay_manager is not None:
            application.state.custom_rule_overlay_manager = custom_rule_overlay_manager
        else:
            application.state.custom_rule_overlay_manager = CustomRuleOverlayManager(store=store)
        yield

    application = FastAPI(
        title="EXL PS3 High-Throughput Rules Engine API",
        version="1.0.0",
        description=(
            "FastAPI backend exposing CMS NCCI PTP/MUE claim evaluation, strict DOS-based "
            "quarterly rule resolution, explicit simulation mode, unified explanations, and "
            "zero-downtime atomic rule hot reload."
        ),
        lifespan=lifespan,
    )

    # Pre-initialize app.state attributes safely before lifespan enters
    application.state.repository_factory = factory
    application.state.hot_reload_manager = (
        RuleHotReloadManager(initial_repository) if initial_repository is not None else None
    )
    application.state.custom_rule_store = custom_rule_store
    application.state.custom_rule_parser = NLRuleParser()
    application.state.custom_rule_overlay_manager = custom_rule_overlay_manager

    origins = _resolve_cors_origins(cors_origins)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Accept", "X-Request-ID"],
    )

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while handling %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred."},
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        tags=["Health"],
        summary="Check API health and active runtime bundle availability",
        responses={
            503: {
                "model": HealthResponse,
                "description": "Service is running but no active runtime bundle is loaded.",
            },
        },
    )
    def health_check(request: Request) -> HealthResponse | JSONResponse:
        manager: RuleHotReloadManager | None = getattr(request.app.state, "hot_reload_manager", None)
        if manager is None:
            payload = HealthResponse(
                status="unavailable",
                active_bundle_available=False,
            )
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content=payload.model_dump(mode="json"),
            )
        bundle = manager.acquire_active_bundle()
        return HealthResponse(
            status="ok",
            active_bundle_available=True,
            active_snapshot_id=bundle.snapshot_id,
            loaded_quarters=list(bundle.snapshot.loaded_quarters),
        )

    application.include_router(claims.router)
    application.include_router(rules.router)
    application.include_router(custom_rules.router)
    return application


# Default ASGI entrypoint for Uvicorn (loads rule tables inside lifespan, NOT at import time)
app = create_app()
