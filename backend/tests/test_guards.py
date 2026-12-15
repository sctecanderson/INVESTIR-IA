from datetime import UTC, datetime, timedelta

from app.domain.provenance import DataMode, DataProvenance, DataQuality
from app.guards.gate import evaluate_gate
from app.guards.validation import validate_candles
from tests.helpers import flat_session

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
MAX = timedelta(seconds=180)


def prov(age_s: int = 10, q: DataQuality = DataQuality.DEMO, source: str = "x", tz: bool = True) -> DataProvenance:
    t = NOW - timedelta(seconds=age_s)
    return DataProvenance(source, DataMode.SIMULATED, q, t if tz else t.replace(tzinfo=None))


def codes(**kw: object) -> list[str]:
    args = {"provenance": prov(), "issues": [], "bars_5m": 100, "now": NOW, "max_age": MAX} | kw
    return evaluate_gate(**args).codes  # type: ignore[arg-type]


def test_fresh_valid_data_passes() -> None:
    assert codes() == []


def test_stale_data_blocked() -> None:
    assert "DADOS_DESATUALIZADOS" in codes(provenance=prov(age_s=400))


def test_unverified_quality_blocked() -> None:
    assert "QUALIDADE_NAO_VERIFICADA" in codes(provenance=prov(q=DataQuality.UNVERIFIED))


def test_missing_or_blank_origin_blocked() -> None:
    assert "ORIGEM_AUSENTE" in codes(provenance=None)
    assert "ORIGEM_AUSENTE" in codes(provenance=prov(source="  "))


def test_future_and_naive_timestamps_blocked() -> None:
    assert "TIMESTAMP_FUTURO" in codes(provenance=prov(age_s=-60))
    assert "TIMESTAMP_SEM_FUSO" in codes(provenance=prov(tz=False))


def test_insufficient_history_blocked() -> None:
    assert "DADOS_INSUFICIENTES" in codes(bars_5m=10)


def test_invalid_series_blocked() -> None:
    c = flat_session("WIN", 0, 30)
    c[5]["high"] = c[5]["low"] - 10  # OHLC incoerente
    issues = validate_candles(c, tick=5)
    assert {i.code for i in issues} == {"OHLC_INCONSISTENTE"}
    assert "SERIE_INVALIDA" in codes(issues=issues)


def test_validation_catches_duplicates_order_nan_and_tick() -> None:
    c = flat_session("WIN", 0, 10)
    c[3]["time"] = c[2]["time"]
    c[6]["time"] = c[1]["time"]
    c[8]["close"] = float("nan")
    c[9]["close"] = 128002.0
    found = {i.code for i in validate_candles(c, tick=5)}
    assert {"TIMESTAMP_DUPLICADO", "TIMESTAMP_FORA_DE_ORDEM", "VALOR_NAO_NUMERICO"} <= found
