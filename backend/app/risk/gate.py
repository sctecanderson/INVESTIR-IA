"""Portão pré-operação: reúne validação do plano, regime, circuit breaker, drawdown, pós-stop e tamanho.

Todas as verificações rodam SEMPRE (nenhuma interrompe as outras) e a decisão traz cada uma como `Check`
(passou/falhou + detalhe) e cada falha como `Block` com código estável. Permite ou bloqueia; nunca executa nada.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.risk.breakers import ClosedTrade, daily_loss_status, drawdown_status, revenge_status
from app.risk.errors import RiskInputError
from app.risk.params import ContractSpec, RiskParams
from app.risk.sizing import OrderPlan, PlanIssue, Sizing, size_position, validate_plan

OPERABLE_STATUSES = frozenset({"BUY", "SELL"})  # só sinais confirmados são operáveis


@dataclass(frozen=True)
class Block:
    code: str
    message: str
    detail: dict[str, Any]


@dataclass(frozen=True)
class Check:
    code: str
    passed: bool
    detail: dict[str, Any]


@dataclass(frozen=True)
class Decision:
    allowed: bool
    contracts: int  # 0 quando bloqueado
    sizing: Sizing | None
    blocks: tuple[Block, ...]
    checks: tuple[Check, ...]
    params: dict[str, str]
    evaluated_at: str

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(b.code for b in self.blocks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed, "contracts": self.contracts,
            "sizing": self.sizing.to_dict() if self.sizing else None,
            "blocks": [{"code": b.code, "message": b.message, "detail": b.detail} for b in self.blocks],
            "checks": [{"code": c.code, "passed": c.passed, "detail": c.detail} for c in self.checks],
            "params": self.params, "evaluated_at": self.evaluated_at,
        }


def evaluate(
    plan: OrderPlan,
    spec: ContractSpec,
    params: RiskParams,
    trades: list[ClosedTrade],
    now: datetime,
    *,
    regime: str | None = None,
    signal_status: str | None = None,
    requested_contracts: int | None = None,
) -> Decision:
    """Decide se a operação pode ser aberta. Dados inconsistentes de relógio/trades lançam RiskInputError."""
    blocks: list[Block] = []
    checks: list[Check] = []

    def record(code: str, ok: bool, message: str, detail: dict[str, Any]) -> None:
        checks.append(Check(code, ok, detail))
        if not ok:
            blocks.append(Block(code, message, detail))

    # 1) plano coerente
    issues = validate_plan(plan)
    if plan.symbol != spec.symbol:
        issues.append(PlanIssue("CONTRATO_DIVERGENTE", "Contrato não corresponde ao símbolo do plano.",
                                (("plano", plan.symbol), ("contrato", spec.symbol))))
    if issues:
        for i in issues:
            blocks.append(Block(i.code, i.message, dict(i.detail)))
            checks.append(Check(i.code, False, dict(i.detail)))
    else:
        checks.append(Check("PLANO_VALIDO", True, {}))

    # 2) sinal operável (quando a decisão vem de um sinal)
    if signal_status is not None:
        record("SINAL_NAO_CONFIRMADO", signal_status in OPERABLE_STATUSES,
               "Sinal não está confirmado (só BUY/SELL são operáveis).", {"status": signal_status})

    # 3) regime
    if regime is None:
        checks.append(Check("REGIME_PERMITIDO", True, {"regime": None, "nota": "regime não informado"}))
    else:
        record("REGIME_BLOQUEADO", regime not in params.blocked_regimes,
               "Regime de mercado bloqueia novas entradas.", {"regime": regime})

    # 4-6) limites do dia, drawdown e pós-stop
    daily = daily_loss_status(trades, now, params)
    record("CIRCUIT_BREAKER_DIARIO", not daily.tripped, "Perda diária máxima atingida.", daily.detail)
    dd = drawdown_status(trades, now, params)
    record("DRAWDOWN_MAXIMO", not dd.tripped, "Drawdown máximo atingido.", dd.detail)
    rev = revenge_status(trades, now, params)
    record("REVENGE_TRADING", not rev.tripped, "Janela de bloqueio após stop ainda aberta.", rev.detail)

    # 7) tamanho (só com plano coerente); a folga da perda diária limita o orçamento
    sizing: Sizing | None = None
    if not issues:
        cap = Decimal(daily.detail["remaining"])
        try:
            sizing = size_position(plan, spec, params, budget_cap=cap)
        except RiskInputError:  # defesa: não deveria ocorrer após validate_plan
            sizing = None
    if sizing is not None:
        det = {"contracts": sizing.contracts, "raw_contracts": sizing.raw_contracts, "capped": sizing.capped,
               "risk_per_contract": str(sizing.risk_per_contract), "risk_budget": str(sizing.risk_budget)}
        if not daily.tripped:  # com o circuit breaker acionado a folga é 0: a causa já foi registrada acima
            record("TAMANHO_ZERO", sizing.contracts >= 1,
                   "Risco de 1 contrato excede o orçamento de risco disponível.", det)
        if requested_contracts is not None:
            ok = (not isinstance(requested_contracts, bool) and isinstance(requested_contracts, int)
                  and 1 <= requested_contracts <= sizing.contracts)
            record("TAMANHO_EXCEDIDO", ok, "Quantidade solicitada fora do permitido.",
                   {"solicitado": str(requested_contracts), "permitido": sizing.contracts})

    allowed = not blocks
    return Decision(allowed, sizing.contracts if allowed and sizing else 0, sizing, tuple(blocks), tuple(checks),
                    params.snapshot(), now.isoformat())

