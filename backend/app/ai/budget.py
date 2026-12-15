"""Regras puras de orçamento (sem banco): quem consulta o gasto é a camada de serviço."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.result import BUDGET, UNKNOWN_COST

EPS = 1e-9


@dataclass(frozen=True)
class BudgetPolicy:
    total_usd: float | None  # acumulado por fornecedor; None = sem teto
    daily_usd: float | None = None  # por dia UTC; None = sem teto diário


def worst_case_cost_usd(prices: tuple[float, float] | None, input_tokens: int, max_output_tokens: int) -> float | None:
    """Custo máximo possível de uma chamada (entrada estimada + teto de saída). None = preço desconhecido."""
    if prices is None:
        return None
    return round((input_tokens * prices[0] + max_output_tokens * prices[1]) / 1_000_000, 6)


def check_budget(
    policy: BudgetPolicy, worst: float | None, spent_total: float, spent_today: float, reserved: float
) -> str | None:
    """None = pode chamar; senão o status que bloqueia. Custo desconhecido NUNCA passa."""
    if worst is None:
        return UNKNOWN_COST
    if policy.total_usd is not None and spent_total + reserved + worst > policy.total_usd + EPS:
        return BUDGET
    if policy.daily_usd is not None and spent_today + reserved + worst > policy.daily_usd + EPS:
        return BUDGET
    return None
