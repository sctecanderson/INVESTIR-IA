"""Modelo de custos para backtesting: corretagem/emolumentos, spread e slippage.

Valores de contrato são parâmetros (não verdades de mercado): conferir com a B3/corretora
antes de qualquer uso real.
"""

from __future__ import annotations

from dataclasses import dataclass

Side = int  # +1 compra, -1 venda


@dataclass(frozen=True)
class ContractSpec:
    symbol: str
    point_value: float  # R$ por ponto, por contrato
    tick: float  # pontos


# Especificações usadas apenas na demonstração/backtest simulado.
WIN = ContractSpec("WIN", point_value=0.20, tick=5.0)
WDO = ContractSpec("WDO", point_value=10.0, tick=0.5)


@dataclass(frozen=True)
class CostModel:
    spec: ContractSpec
    fee_per_contract_per_side: float = 0.0  # R$ (corretagem + emolumentos)
    spread_points: float = 0.0  # spread total; metade paga em cada lado
    slippage_ticks: float = 0.0  # por execução, sempre contra o operador

    def fill_price(self, price: float, side: Side) -> float:
        """Preço efetivo: compra paga acima, venda recebe abaixo."""
        adverse = self.spread_points / 2 + self.slippage_ticks * self.spec.tick
        return price + side * adverse

    def round_trip_pnl(self, entry: float, exit_: float, side: Side, contracts: int = 1) -> float:
        """P&L líquido (R$) de uma operação completa, já com custos."""
        e = self.fill_price(entry, side)
        x = self.fill_price(exit_, -side)
        gross_points = (x - e) * side
        fees = 2 * self.fee_per_contract_per_side * contracts
        return gross_points * self.spec.point_value * contracts - fees
