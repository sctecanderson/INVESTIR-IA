"""Rastreabilidade de dados: origem, timestamp e qualidade (seção 8 da especificação)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class DataMode(str, Enum):
    SIMULATED = "SIMULATED"
    DELAYED = "DELAYED"
    REALTIME = "REALTIME"


class DataQuality(str, Enum):
    DEMO = "DEMO"  # fictício, íntegro, sem valor de mercado
    VALIDATED = "VALIDATED"
    UNVERIFIED = "UNVERIFIED"


@dataclass(frozen=True)
class DataProvenance:
    source: str
    mode: DataMode
    quality: DataQuality
    as_of: datetime  # timestamp (tz-aware) do último dado

    def is_stale(self, now: datetime, max_age: timedelta) -> bool:
        """`now` é o relógio da fonte (no simulador, o relógio simulado)."""
        return now - self.as_of > max_age


def may_generate_signal(p: DataProvenance, now: datetime, max_age: timedelta) -> bool:
    """Guard simples (origem/qualidade/idade). O gate completo está em app.guards.gate."""
    if p.quality is DataQuality.UNVERIFIED:
        return False
    return not p.is_stale(now, max_age)
