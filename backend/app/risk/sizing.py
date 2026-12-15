"""Plano de operação, validação e dimensionamento determinístico por contrato (compra e venda)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Any

from app.risk.errors import RiskInputError
from app.risk.params import ContractSpec, RiskParams, to_decimal

LONG, SHORT = "COMPRA", "VENDA"


@dataclass(frozen=True)
class OrderPlan:
    """Plano da operação. Campos ausentes/ilegíveis ficam None e viram bloqueio explícito, nunca exceção."""

    symbol: str
    direction: str
    entry: Decimal | None
    stop: Decimal | None
    targets: tuple[Decimal | None, ...]  # None = alvo ilegível (vira ALVO_INCOERENTE)

    @classmethod
    def of(cls, symbol: str, direction: str, entry: Any, stop: Any, targets: Any = ()) -> OrderPlan:
        raw = targets if isinstance(targets, (list, tuple)) else ()
        return cls(symbol, direction, to_decimal(entry), to_decimal(stop), tuple(to_decimal(t) for t in raw))


@dataclass(frozen=True)
class PlanIssue:
    code: str
    message: str
    detail: tuple[tuple[str, str], ...] = ()


def validate_plan(plan: OrderPlan) -> list[PlanIssue]:
    """Todos os problemas do plano (lista vazia = plano coerente). Não lança exceção."""
    out: list[PlanIssue] = []
    if plan.direction not in (LONG, SHORT):
        out.append(PlanIssue("DIRECAO_INVALIDA", "Direção deve ser COMPRA ou VENDA.", (("direcao", str(plan.direction)),)))
    if plan.entry is None or plan.stop is None or not plan.targets:
        missing = [n for n, v in (("entrada", plan.entry), ("stop", plan.stop), ("alvo", plan.targets or None)) if v is None]
        out.append(PlanIssue("PLANO_INCOMPLETO", "Plano sem entrada, stop ou alvo.", (("ausentes", ",".join(missing)),)))
    for name, v in (("entrada", plan.entry), ("stop", plan.stop)):
        if v is not None and v <= 0:
            out.append(PlanIssue("PRECO_INVALIDO", f"{name.capitalize()} deve ser positiva.", ((name, str(v)),)))
    if plan.entry is None or plan.stop is None or plan.direction not in (LONG, SHORT):
        return out
    long = plan.direction == LONG
    if (plan.stop >= plan.entry) if long else (plan.stop <= plan.entry):
        side = "abaixo" if long else "acima"
        out.append(PlanIssue("STOP_INCOERENTE", f"Stop deve ficar {side} da entrada em operação {plan.direction.lower()}.",
                             (("entrada", str(plan.entry)), ("stop", str(plan.stop)))))
    for i, t in enumerate(plan.targets, 1):
        if t is None or (t <= plan.entry if long else t >= plan.entry):
            side = "acima" if long else "abaixo"
            out.append(PlanIssue("ALVO_INCOERENTE", f"Alvo {i} deve ficar {side} da entrada.",
                                 (("alvo", str(t)), ("entrada", str(plan.entry)))))
    return out


@dataclass(frozen=True)
class Sizing:
    contracts: int  # após o teto de contratos
    raw_contracts: int  # só pelo risco, antes do teto
    capped: bool  # o teto de contratos reduziu o resultado
    stop_distance_points: Decimal  # distância até o stop, arredondada PARA CIMA ao tick
    risk_per_contract: Decimal  # R$
    risk_budget: Decimal  # R$ efetivamente usado como orçamento
    risk_total: Decimal  # R$ em risco com `contracts`
    reward_risk: tuple[Decimal, ...]  # por alvo, truncado a 2 casas

    def to_dict(self) -> dict[str, Any]:
        return {
            "contracts": self.contracts, "raw_contracts": self.raw_contracts, "capped": self.capped,
            "stop_distance_points": str(self.stop_distance_points), "risk_per_contract": str(self.risk_per_contract),
            "risk_budget": str(self.risk_budget), "risk_total": str(self.risk_total),
            "reward_risk": [str(r) for r in self.reward_risk],
        }


def size_position(
    plan: OrderPlan, spec: ContractSpec, params: RiskParams, budget_cap: Decimal | None = None
) -> Sizing:
    """Contratos = piso(orçamento / risco por contrato), limitado por `max_contracts`.

    - A distância até o stop sobe ao próximo múltiplo do tick (nunca subestima o risco).
    - O orçamento é o risco por operação; `budget_cap` (ex.: folga restante da perda diária) só o reduz.
    - Arredondamento sempre para baixo; pode resultar em 0 contrato (o portão transforma em bloqueio).
    - Plano incoerente → RiskInputError.
    """
    issues = validate_plan(plan)
    if issues:
        raise RiskInputError("; ".join(i.code for i in issues))
    if plan.symbol != spec.symbol:
        raise RiskInputError(f"contrato {spec.symbol} não corresponde ao símbolo do plano ({plan.symbol})")
    assert plan.entry is not None and plan.stop is not None
    distance = (abs(plan.entry - plan.stop) / spec.tick).to_integral_value(ROUND_UP) * spec.tick
    per_contract = distance * spec.point_value
    budget = params.risk_budget
    if budget_cap is not None:
        budget = min(budget, max(budget_cap, Decimal(0)))
    raw = int(budget // per_contract)
    contracts = min(raw, params.max_contracts)
    rr = tuple(
        (abs(t - plan.entry) / distance).quantize(Decimal("0.01"), ROUND_DOWN) for t in plan.targets if t is not None
    )
    return Sizing(contracts, raw, contracts < raw, distance, per_contract, budget, per_contract * contracts, rr)
