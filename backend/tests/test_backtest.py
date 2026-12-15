import pytest

from app.backtest.costs import WDO, WIN, CostModel
from app.backtest.splits import walk_forward


def test_costs_reduce_pnl() -> None:
    free = CostModel(WIN)
    costly = CostModel(WIN, fee_per_contract_per_side=0.25, spread_points=5, slippage_ticks=1)
    assert free.round_trip_pnl(128000, 128100, +1) == pytest.approx(20.0)
    assert costly.round_trip_pnl(128000, 128100, +1) < free.round_trip_pnl(128000, 128100, +1)


def test_slippage_is_adverse_both_sides() -> None:
    m = CostModel(WDO, slippage_ticks=1)
    assert m.fill_price(5800, +1) == 5800.5
    assert m.fill_price(5800, -1) == 5799.5


def test_short_pnl_sign() -> None:
    assert CostModel(WDO).round_trip_pnl(5800, 5790, -1) == pytest.approx(100.0)


def test_walk_forward_never_leaks() -> None:
    folds = list(walk_forward(100, train_size=40, test_size=10, embargo=2))
    assert len(folds) == 5
    for f in folds:
        assert max(f.train) + 2 < min(f.test)
    # testes não se sobrepõem entre folds
    ends = [f.test.stop for f in folds]
    assert all(folds[i + 1].test.start >= ends[i] for i in range(len(folds) - 1))


def test_walk_forward_expanding_and_validation() -> None:
    assert list(walk_forward(50, 20, 10, expanding=True))[1].train.start == 0
    with pytest.raises(ValueError):
        list(walk_forward(50, 0, 10))
