from app.quant.aggregate import aggregate
from app.quant.engine import MODEL_VERSION, STRATEGY_VERSIONS, evaluate
from tests.helpers import breakout_session, flat_session, history_then


def c5(symbol: str, today: list) -> list:  # type: ignore[type-arg]
    return aggregate(history_then(symbol, today), 5)


def test_orb_buy_on_upside_breakout() -> None:
    drafts = evaluate("WIN", c5("WIN", breakout_session("WIN", 2, up=True)))
    orb = [d for d in drafts if d.strategy.startswith("Rompimento")]
    assert orb and orb[0].status == "BUY" and orb[0].direction == "COMPRA"
    d = orb[0]
    assert d.stop < d.reference_price < d.targets[0] < d.targets[1]
    assert 1.3 <= d.risk_reward <= 1.7  # ~1,5R (alvo ajustado ao tick)
    assert d.strategy_version == STRATEGY_VERSIONS[d.strategy]


def test_orb_sell_on_downside_breakout() -> None:
    d = next(x for x in evaluate("WIN", c5("WIN", breakout_session("WIN", 2, up=False))) if x.strategy.startswith("Rompimento"))
    assert d.status == "SELL" and d.direction == "VENDA"
    assert d.targets[0] < d.reference_price < d.stop


def test_flat_market_has_no_confirmed_signal() -> None:
    drafts = evaluate("WIN", c5("WIN", flat_session("WIN", 2)))
    assert all(d.status == "WATCHING" for d in drafts)


def test_engine_is_deterministic() -> None:
    data = c5("WDO", breakout_session("WDO", 2))
    assert evaluate("WDO", data) == evaluate("WDO", data)


def test_scores_are_bounded_and_never_calibrated_claims() -> None:
    for d in evaluate("WIN", c5("WIN", breakout_session("WIN", 2))):
        assert 0 <= d.score <= 100
    assert MODEL_VERSION.startswith("quant-score")


def test_insufficient_history_returns_nothing() -> None:
    assert evaluate("WIN", aggregate(flat_session("WIN", 0, 40), 5)) == []


def test_aggregate_drops_incomplete_bucket() -> None:
    c = flat_session("WIN", 0, 13)
    assert len(aggregate(c, 5)) == 2
    assert len(aggregate(c, 5, complete_only=False)) == 3
