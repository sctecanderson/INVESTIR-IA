"""Diário 8.2 (commit 2): configuração por ambiente dos custos (padrão 0; nenhum valor de mercado embutido)."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from app.config import Settings
from app.journal import JournalCosts
from app.services.journal import costs_from_settings, demo_spec

JOURNAL_VARS = ("JOURNAL_FEE_PER_CONTRACT_PER_SIDE", "JOURNAL_SPREAD_POINTS", "JOURNAL_SLIPPAGE_TICKS",
                "JOURNAL_TIMEZONE", "JOURNAL_MIN_SAMPLE")


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1/z")
    for v in JOURNAL_VARS:
        monkeypatch.delenv(v, raising=False)


def test_defaults_are_zero_costs() -> None:
    s = Settings.from_env()
    assert (s.journal_fee_per_contract_per_side, s.journal_spread_points, s.journal_slippage_ticks) == (D(0),) * 3
    assert s.journal_timezone == "America/Sao_Paulo" and s.journal_min_sample == 30
    assert costs_from_settings(s) == JournalCosts()


def test_env_overrides_are_decimal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOURNAL_FEE_PER_CONTRACT_PER_SIDE", "0.25")
    monkeypatch.setenv("JOURNAL_SPREAD_POINTS", "5")
    monkeypatch.setenv("JOURNAL_SLIPPAGE_TICKS", "1.5")
    monkeypatch.setenv("JOURNAL_MIN_SAMPLE", "50")
    s = Settings.from_env()
    assert costs_from_settings(s) == JournalCosts(D("0.25"), D(5), D("1.5")) and s.journal_min_sample == 50
    assert isinstance(s.journal_fee_per_contract_per_side, D)


@pytest.mark.parametrize("value", ["abc", "-1", "NaN", "Infinity"])
def test_invalid_costs_are_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("JOURNAL_SPREAD_POINTS", value)
    with pytest.raises(RuntimeError, match="JOURNAL_SPREAD_POINTS"):
        Settings.from_env()


def test_demo_specs_are_never_homologated() -> None:
    for sym, pv, tick in (("WIN", D("0.2"), D(5)), ("WDO", D(10), D("0.5"))):
        spec = demo_spec(sym)
        assert (spec.point_value, spec.tick, spec.homologated) == (pv, tick, False)
        assert spec.snapshot()["status"] == "DEMONSTRACAO_NAO_HOMOLOGADA"
    from app.journal import JournalInputError
    with pytest.raises(JournalInputError):
        demo_spec("PETR4")
