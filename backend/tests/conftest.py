from __future__ import annotations

import os
import socket
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.ai.provider import AnalysisProvider
from app.config import Settings
from app.data_providers.base import MarketDataProvider
from app.main import create_app

_LOCAL = {"127.0.0.1", "::1", "localhost", "0.0.0.0", ""}
EXTERNAL_ATTEMPTS: list[str] = []


@pytest.fixture(autouse=True)
def _no_external_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Prova de que a suíte não faz chamadas externas: qualquer conexão fora do loopback falha o teste."""
    real = socket.socket.connect

    def guard(self: socket.socket, address: object, *a: object, **k: object) -> object:
        host = address[0] if isinstance(address, tuple) else None  # AF_UNIX (str) é local
        if isinstance(host, str) and host not in _LOCAL:
            EXTERNAL_ATTEMPTS.append(host)
            raise AssertionError(f"chamada externa bloqueada nos testes: {host}")
        return real(self, address, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(socket.socket, "connect", guard)
    yield


ROOT = Path(__file__).resolve().parents[1]
TABLES = "journal_events, journal_trades, ai_rejected_outputs, ai_analyses, signal_state_changes, signal_blocks, signals, data_snapshots"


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
        # único caminho de limpeza: o banco precisa terminar em `_test` e a exceção vale só nesta transação
        c.execute(text("SET LOCAL journal.allow_truncate = 'on'"))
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

    def factory(provider: MarketDataProvider | None = None, ai_client: AnalysisProvider | None = None,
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
