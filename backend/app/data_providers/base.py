"""Contrato dos provedores de dados do backend. Provedores reais da B3 virão depois de validados."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.domain.provenance import DataMode, DataProvenance
from app.quant.indicators import Candle


class MarketDataProvider(Protocol):
    source: str
    mode: DataMode

    def symbols(self) -> list[str]: ...
    def candles_1m(self, symbol: str) -> list[Candle]: ...
    def now(self) -> datetime:
        """Relógio da fonte (tz-aware). No simulador é o relógio simulado."""
        ...

    def last_bar_time(self, symbol: str) -> datetime | None: ...
    def provenance(self, symbol: str) -> DataProvenance | None: ...
