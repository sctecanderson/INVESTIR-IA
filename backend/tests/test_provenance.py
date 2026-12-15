from datetime import UTC, datetime, timedelta

from app.domain.provenance import DataMode, DataProvenance, DataQuality, may_generate_signal

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=UTC)


def p(mode: DataMode, age_s: int, q: DataQuality = DataQuality.VALIDATED) -> DataProvenance:
    return DataProvenance("x", mode, q, NOW - timedelta(seconds=age_s))


def test_stale_realtime_blocks_signal() -> None:
    assert not may_generate_signal(p(DataMode.REALTIME, 120), NOW, timedelta(seconds=30))


def test_fresh_realtime_allows_signal() -> None:
    assert may_generate_signal(p(DataMode.REALTIME, 5), NOW, timedelta(seconds=30))


def test_unverified_quality_blocks_signal() -> None:
    assert not may_generate_signal(
        p(DataMode.REALTIME, 1, DataQuality.UNVERIFIED), NOW, timedelta(seconds=30)
    )
