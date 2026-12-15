"""Orquestra provedor → validação → gate → persistência, e produz eventos para o WebSocket."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.data_providers.base import MarketDataProvider
from app.data_providers.simulated import PARAMS
from app.guards.gate import GateDecision
from app.guards.validation import Issue, validate_candles
from app.quant.aggregate import aggregate
from app.services import signals as svc

Event = dict[str, Any]


class Runner:
    def __init__(self, provider: MarketDataProvider, sessions: sessionmaker[Session], settings: Settings) -> None:
        self.provider = provider
        self.sessions = sessions
        self.settings = settings

    @property
    def max_age(self) -> timedelta:
        return timedelta(seconds=self.settings.data_max_age_s)

    def analyse(self, symbol: str) -> tuple[list[Any], list[Issue]]:
        """Candles 5m completos (últimas ~3 sessões) + problemas de integridade da série de 1m."""
        c1 = self.provider.candles_1m(symbol)[-3 * 540 - 60 :]
        issues = validate_candles(c1, tick=PARAMS[symbol]["tick"])
        return aggregate(c1, 5), issues

    def evaluate(self, symbol: str) -> tuple[svc.ProcessResult, list[Event]]:
        c5, issues = self.analyse(symbol)
        prov = self.provider.provenance(symbol)
        with self.sessions() as db:
            res = svc.process(db, symbol, c5, prov, issues, self.provider.now(), self.max_age,
                              timedelta(minutes=self.settings.signal_ttl_min))
            events = self._events(symbol, res)
        return res, events

    def _events(self, symbol: str, res: svc.ProcessResult) -> list[Event]:
        from app.api.schemas import SignalOut  # import local: evita ciclo api ↔ services

        ev: list[Event] = []
        if not res.decision.allowed:
            ev.append({"type": "blocked", "symbol": symbol, "reasons": res.decision.reasons})
        for s in res.created:
            ev.append({"type": "signal", "action": "created",
                       "signal": SignalOut.from_row(s).model_dump(mode="json", by_alias=True)})
        for s, ch in res.changed:
            ev.append({"type": "signal", "action": "changed", "from": ch.from_status, "to": ch.to_status,
                       "signal": SignalOut.from_row(s).model_dump(mode="json", by_alias=True)})
        return ev

    def decision(self, symbol: str) -> GateDecision:
        from app.guards.gate import evaluate_gate

        c5, issues = self.analyse(symbol)
        return evaluate_gate(self.provider.provenance(symbol), issues, len(c5), self.provider.now(), self.max_age)
