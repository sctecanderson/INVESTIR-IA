from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIClient
from app.config import Settings
from app.data_providers.base import MarketDataProvider
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
TABLES = "ai_analyses, signal_state_changes, signal_blocks, signals, data_snapshots"


def _alembic(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session")
def db_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL não definida (testes de integração exigem PostgreSQL)")
    command.downgrade(_alembic(url), "base")
    command.upgrade(_alembic(url), "head")  # o próprio esquema de testes vem das migrações
    return url


@pytest.fixture()
def engine(db_url: str) -> Iterator[Engine]:
    eng = create_engine(db_url)
    with eng.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine: Engine) -> Iterator[Session]:
    with sessionmaker(engine, expire_on_commit=False)() as s:
        yield s


@pytest.fixture()
def make_client(db_url: str, engine: Engine) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def factory(provider: MarketDataProvider | None = None, ai_client: AIClient | None = None,
                **overrides: object) -> TestClient:
        opts: dict[str, object] = {"sim_autostart": False, "sim_controls": True} | overrides
        cfg = Settings(database_url=db_url, **opts)  # type: ignore[arg-type]
        tc = TestClient(create_app(cfg, provider, ai_client))
        tc.__enter__()
        clients.append(tc)
        return tc

    yield factory
    for c in clients:
        c.__exit__(None, None, None)
