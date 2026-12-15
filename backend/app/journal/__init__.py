"""Diário de Operações (etapa 8.2): registro MANUAL e SIMULADO de operações, com trilha append-only.

Regras de arquitetura (verificadas em tests/test_journal_isolation.py):
- biblioteca pura: só stdlib (decimal, dataclasses, datetime, zoneinfo, typing);
- sem IA, sem rede, sem banco, sem corretora, sem execução ou envio de ordens;
- não importa o motor quantitativo, as guardas nem o Risk Engine (a ponte para o Risk fica em `app/services`);
- o estado de uma operação é sempre PROJETADO dos eventos (nada é editado nem apagado).
"""

from app.journal import states
from app.journal.calc import ContractSpec, JournalCosts, Result, compute_result
from app.journal.digest import Digest, DigestParams, weekly_digest
from app.journal.errors import JournalInputError, TransitionError
from app.journal.model import Event, TradeHeader, TradeView, project
from app.journal.stats import Stats, compute_stats

__all__ = [
    "ContractSpec", "Digest", "DigestParams", "Event", "JournalCosts", "JournalInputError", "Result", "Stats",
    "TradeHeader", "TradeView", "TransitionError", "compute_result", "compute_stats", "project", "states",
    "weekly_digest",
]
