"""Fábrica da aplicação FastAPI. Sem rotas de ordens, sem integração com corretoras."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.provider import AnalysisProvider
from app.api import journal_errors
from app.api.journal_routes import router as journal_router
from app.api.routes import VERSION, router
from app.api.ws import Hub
from app.config import Settings
from app.data_providers.base import MarketDataProvider
from app.data_providers.simulated import SimulatedProvider
from app.db.session import make_engine, make_session_factory
from app.services import ticker
from app.services.ai_factory import budget_for, make_provider, price_overrides
from app.services.analysis import AnalysisService
from app.services.runner import Runner


def create_app(
    settings: Settings | None = None, provider: MarketDataProvider | None = None, ai_client: AnalysisProvider | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()
    engine = make_engine(cfg.database_url)
    runner = Runner(provider or SimulatedProvider(), make_session_factory(engine), cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        task = ticker.start(app) if cfg.sim_autostart else None
        try:
            yield
        finally:
            if task:
                await ticker.stop(task)
            engine.dispose()

    app = FastAPI(title="Dinho INVESTIR-IA API", version=VERSION, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=list(cfg.cors_origins), allow_methods=["GET", "POST"], allow_headers=["*"],
        expose_headers=["Idempotent-Replayed"],  # o navegador só lê este cabeçalho (Diário) se for exposto
    )
    app.state.runner = runner
    ai = ai_client or make_provider(cfg)
    app.state.ai = AnalysisService(runner, ai, cfg.ai_max_per_minute, budget_for(cfg), price_overrides(cfg),
                                 cfg.ai_store_rejected, cfg.ai_rejected_retention_days)
    app.state.hub = Hub()
    journal_errors.install(app)
    app.include_router(router)
    app.include_router(journal_router)
    return app


def app_factory() -> FastAPI:  # uvicorn app.main:app_factory --factory
    return create_app()
