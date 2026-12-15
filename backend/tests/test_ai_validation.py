"""Guarda de política da saída da IA + utilidades de entrada/precificação."""

from __future__ import annotations

import pytest

from app.ai.pricing import estimate_cost_usd
from app.ai.schemas import AnalysisInput, DataFacts, MarketFacts, SignalFacts
from app.ai.validation import check_explanation
from tests.ai_fakes import good_explanation


def make_input(**market: object) -> AnalysisInput:
    sig = SignalFacts(
        id="SIM-WIN-00001", symbol="WIN", direction="COMPRA", status="WATCHING", strategy="Rompimento",
        strategy_version="1.0.0", model_version="m1", issued_at="2026-12-09T12:40:00+00:00",
        reference_price=128150.0, stop=128000.0, targets=(128300.0, 128450.0), risk_reward=1.45, score=62,
        calibration="NAO_CALIBRADO", regime="TENDENCIA", confirmation=("volume",), invalidation=("fecha abaixo",),
        history=(),
    )
    mk = {"last_close": 128150.0, "ema9": 128120.5, "rsi14": 61.2} | market
    data = DataFacts(source="Simulado", mode="SIMULATED", quality="DEMO", as_of="2026-12-09T12:45:00+00:00",
                     signals_allowed=True, gate_reasons=())
    return AnalysisInput(signal=sig, market=MarketFacts(**mk), data=data, unavailable=("notícias",))  # type: ignore[arg-type]


@pytest.mark.parametrize("text", [
    "Há 80% de chance de lucro.", "A probabilidade de lucro é alta.", "O score de 62 indica probabilidade de acerto.",
    "Operação garantida pelo rompimento.", "Entrada sem risco.", "Esse trade tem 70% de acerto.",
])
def test_probability_and_guarantee_language_is_rejected(text: str) -> None:
    v = check_explanation(good_explanation(summary=text), make_input())
    assert not v.ok and "PROBABILIDADE_OU_GARANTIA" in v.violations


@pytest.mark.parametrize("text", ["Compre agora.", "Execute a ordem.", "Abra uma posição comprada.", "Envie ordem a mercado."])
def test_order_or_recommendation_language_is_rejected(text: str) -> None:
    v = check_explanation(good_explanation(why_generated=[text]), make_input())
    assert not v.ok and "RECOMENDACAO_OU_ORDEM" in v.violations


def test_clean_explanation_passes() -> None:
    v = check_explanation(good_explanation(), make_input())
    assert v.ok and v.violations == []


def test_numbers_must_come_from_input_else_warning() -> None:
    ok = check_explanation(good_explanation(facts=["Último preço 128.150 e EMA 9 em 128.120,5."]), make_input())
    assert ok.warnings == []
    bad = check_explanation(good_explanation(facts=["Preço em 130.000."]), make_input())
    assert any(w.startswith("NUMERO_FORA_DOS_DADOS") for w in bad.warnings) and bad.ok


def test_missing_market_fields_are_listed_by_server() -> None:
    inp = make_input()
    assert "VWAP" in inp.missing_market_fields() and "último preço" not in inp.missing_market_fields()


def test_pricing_estimates() -> None:
    assert estimate_cost_usd("claude-opus-5-5", 2200, 2500) == pytest.approx(0.0588, abs=1e-4)
    assert estimate_cost_usd("claude-haiku-5-5", 2200, 2500) == pytest.approx(0.00147, abs=1e-5)
    assert estimate_cost_usd("modelo-desconhecido", 1, 1) is None
