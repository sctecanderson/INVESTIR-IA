"""Resultado financeiro de uma operação: bruto, custos e líquido (Decimal, centavos, determinístico).

Mesma REGRA do `backtest.costs` (compra paga acima e venda recebe abaixo; spread e derrapagem sempre CONTRA o operador;
taxas por contrato e por lado), mas com DUAS diferenças de implementação, ambas intencionais e testadas
(tests/test_journal_calc_equivalence.py): aqui tudo é Decimal (o backtest usa float) e cada parcela (bruto, taxas,
execução) é arredondada a centavos antes de somar, para que as parcelas fechem exatamente (o backtest não arredonda).
Efeito: diferença contra o backtest ≤ R$ 0,015 por operação (3 × meio centavo), nula quando as parcelas já são centavos. Custos são PARÂMETROS (padrão 0): nenhum valor de mercado
embutido. Todos os preços são os INFORMADOS pelo operador; nada aqui consulta mercado nem envia ordens.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from app.journal.errors import JournalInputError
from app.journal.numbers import money, to_decimal

CALC_VERSION = "1"
LONG, SHORT = "COMPRA", "VENDA"
ZERO = Decimal(0)


def _need(name: str, v: Any, *, positive: bool = False) -> Decimal:
    d = to_decimal(v)
    if d is None:
        raise JournalInputError(f"{name} deve ser um número finito (recebido: {v!r})")
    if (d <= 0) if positive else (d < 0):
        raise JournalInputError(f"{name} deve ser {'positivo' if positive else 'não negativo'}")
    return d


@dataclass(frozen=True)
class ContractSpec:
    """Especificação do contrato (entrada). `homologated=False`: demonstração, NÃO homologada para uso real."""

    symbol: str
    point_value: Decimal  # R$ por ponto, por contrato
    tick: Decimal  # pontos
    homologated: bool = False

    def __post_init__(self) -> None:
        if not self.symbol:
            raise JournalInputError("symbol é obrigatório")
        object.__setattr__(self, "point_value", _need("point_value", self.point_value, positive=True))
        object.__setattr__(self, "tick", _need("tick", self.tick, positive=True))

    def snapshot(self) -> dict[str, str]:
        status = "HOMOLOGADA" if self.homologated else "DEMONSTRACAO_NAO_HOMOLOGADA"
        return {"symbol": self.symbol, "point_value": str(self.point_value), "tick": str(self.tick),
                "homologated": str(self.homologated).lower(), "status": status}


@dataclass(frozen=True)
class JournalCosts:
    """Custos configuráveis; padrão 0 (nenhum valor de mercado embutido)."""

    fee_per_contract_per_side: Decimal = ZERO  # R$ (corretagem + emolumentos)
    spread_points: Decimal = ZERO  # spread total em pontos (metade em cada lado)
    slippage_ticks: Decimal = ZERO  # derrapagem por execução, em ticks

    def __post_init__(self) -> None:
        for name in ("fee_per_contract_per_side", "spread_points", "slippage_ticks"):
            object.__setattr__(self, name, _need(name, getattr(self, name)))

    def snapshot(self) -> dict[str, str]:
        return {"fee_per_contract_per_side": str(self.fee_per_contract_per_side),
                "spread_points": str(self.spread_points), "slippage_ticks": str(self.slippage_ticks)}


@dataclass(frozen=True)
class Result:
    gross: Decimal  # R$, sem custos
    fees: Decimal  # R$, taxas (2 lados)
    execution_cost: Decimal  # R$, spread + derrapagem
    costs_total: Decimal  # fees + execution_cost
    net: Decimal  # gross − costs_total (as partes somam exatamente)
    gross_points: Decimal  # pontos por contrato, sem custos
    initial_risk: Decimal | None  # R$ entre entrada e stop planejado (None sem stop)
    r_multiple: Decimal | None  # net / initial_risk (None sem stop)
    calc_version: str = CALC_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in self.__dict__.items()}


def compute_result(
    direction: str,
    entry: Decimal,
    exit_: Decimal,
    contracts: int,
    spec: ContractSpec,
    costs: JournalCosts,
    planned_stop: Decimal | None = None,
) -> Result:
    """Resultado de uma operação completa (todos os contratos).

    bruto = (saída − entrada) × lado × R$/ponto × contratos
    taxas = 2 × taxa × contratos
    execução = (spread + 2 × derrapagem × tick) × R$/ponto × contratos
    líquido = bruto − taxas − execução   (cada parcela em centavos; líquido = soma exata das parcelas)
    """
    if direction not in (LONG, SHORT):
        raise JournalInputError("direction deve ser COMPRA ou VENDA")
    entry, exit_ = _need("entry", entry, positive=True), _need("exit", exit_, positive=True)
    if isinstance(contracts, bool) or not isinstance(contracts, int) or contracts < 1:
        raise JournalInputError("contracts deve ser inteiro >= 1")
    side = 1 if direction == LONG else -1
    pts = (exit_ - entry) * side
    n = Decimal(contracts)
    gross = money(pts * spec.point_value * n)
    fees = money(2 * costs.fee_per_contract_per_side * n)
    exec_cost = money((costs.spread_points + 2 * costs.slippage_ticks * spec.tick) * spec.point_value * n)
    total = fees + exec_cost
    risk: Decimal | None = None
    r: Decimal | None = None
    if planned_stop is not None:
        risk = money(abs(entry - planned_stop) * spec.point_value * n)
        if risk > 0:
            r = ((gross - total) / risk).quantize(Decimal("0.01"), ROUND_HALF_EVEN)
    return Result(gross, fees, exec_cost, total, gross - total, pts, risk, r)
