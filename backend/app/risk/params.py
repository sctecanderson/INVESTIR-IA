"""Parâmetros do Risk Engine. Tudo configurável.

Os valores padrão (capital R$ 10.000, risco 1%, perda diária 3%, pós-stop 15 min, teto de 5 contratos, drawdown 6%)
são exemplos DEMONSTRATIVOS para o ambiente simulado. NÃO são recomendação de capital, de risco, de limite nem de
tamanho de posição, e não são valores de mercado: cada operador deve definir os seus.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.risk.errors import RiskConfigError

HUNDRED = Decimal(100)


def to_decimal(v: Any) -> Decimal | None:
    """Converte para Decimal; None para ausente, bool, texto não numérico, NaN e infinito."""
    if v is None or isinstance(v, bool):
        return None
    try:
        d = v if isinstance(v, Decimal) else Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _need(name: str, v: Any) -> Decimal:
    d = to_decimal(v)
    if d is None:
        raise RiskConfigError(f"{name} deve ser um número finito (recebido: {v!r})")
    return d


@dataclass(frozen=True)
class ContractSpec:
    """Especificação do contrato, fornecida por quem chama (o Risk Engine não conhece o mercado)."""

    symbol: str
    point_value: Decimal  # R$ por ponto, por contrato
    tick: Decimal  # menor variação de preço, em pontos
    homologated: bool = False  # True só após conferência oficial (B3/corretora); nenhuma especificação do projeto é

    def __post_init__(self) -> None:
        object.__setattr__(self, "point_value", _need("point_value", self.point_value))
        object.__setattr__(self, "tick", _need("tick", self.tick))
        if not self.symbol:
            raise RiskConfigError("symbol é obrigatório")
        if self.point_value <= 0 or self.tick <= 0:
            raise RiskConfigError("point_value e tick devem ser positivos")

    def snapshot(self) -> dict[str, str]:
        status = "HOMOLOGADA" if self.homologated else "DEMONSTRACAO_NAO_HOMOLOGADA"
        return {"symbol": self.symbol, "point_value": str(self.point_value), "tick": str(self.tick),
                "homologated": str(self.homologated).lower(), "status": status}


@dataclass(frozen=True)
class RiskParams:
    capital: Decimal = Decimal(10000)  # R$ (demonstração)
    risk_per_trade_pct: Decimal = Decimal(1)  # % do capital arriscado por operação
    max_daily_loss_pct: Decimal = Decimal(3)  # % do capital: perda diária que aciona o circuit breaker
    stop_cooldown_minutes: int = 15  # bloqueio após uma operação encerrada no stop (0 desliga)
    max_contracts: int = 5  # teto de contratos, independente do cálculo de risco (padrão demonstrativo)
    max_drawdown_pct: Decimal = Decimal(6)  # % do capital: queda pico→vale que aciona o bloqueio (padrão demonstrativo)
    blocked_regimes: frozenset[str] = field(default_factory=frozenset)  # regimes que bloqueiam novas entradas
    timezone: str = "America/Sao_Paulo"  # fuso que define o "dia" do circuit breaker diário

    def __post_init__(self) -> None:
        for name in ("capital", "risk_per_trade_pct", "max_daily_loss_pct", "max_drawdown_pct"):
            object.__setattr__(self, name, _need(name, getattr(self, name)))
        if self.capital <= 0:
            raise RiskConfigError("capital deve ser positivo")
        for name in ("risk_per_trade_pct", "max_daily_loss_pct", "max_drawdown_pct"):
            if not Decimal(0) < getattr(self, name) <= HUNDRED:
                raise RiskConfigError(f"{name} deve estar em (0, 100]")
        if isinstance(self.stop_cooldown_minutes, bool) or not isinstance(self.stop_cooldown_minutes, int):
            raise RiskConfigError("stop_cooldown_minutes deve ser inteiro")
        if self.stop_cooldown_minutes < 0:
            raise RiskConfigError("stop_cooldown_minutes não pode ser negativo")
        if isinstance(self.max_contracts, bool) or not isinstance(self.max_contracts, int) or self.max_contracts < 1:
            raise RiskConfigError("max_contracts deve ser inteiro >= 1")
        object.__setattr__(self, "blocked_regimes", frozenset(self.blocked_regimes))
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
            raise RiskConfigError(f"timezone inválido: {self.timezone!r}") from exc

    @property
    def risk_budget(self) -> Decimal:
        """R$ arriscados por operação."""
        return self.capital * self.risk_per_trade_pct / HUNDRED

    @property
    def daily_loss_limit(self) -> Decimal:
        """R$ de perda diária que aciona o circuit breaker."""
        return self.capital * self.max_daily_loss_pct / HUNDRED

    @property
    def drawdown_limit(self) -> Decimal:
        """R$ de drawdown (pico → vale) que aciona o bloqueio."""
        return self.capital * self.max_drawdown_pct / HUNDRED

    def snapshot(self) -> dict[str, str]:
        """Parâmetros usados numa decisão, para a trilha de auditoria."""
        return {
            "capital": str(self.capital), "risk_per_trade_pct": str(self.risk_per_trade_pct),
            "max_daily_loss_pct": str(self.max_daily_loss_pct), "stop_cooldown_minutes": str(self.stop_cooldown_minutes),
            "max_contracts": str(self.max_contracts), "max_drawdown_pct": str(self.max_drawdown_pct),
            "blocked_regimes": ",".join(sorted(self.blocked_regimes)), "timezone": self.timezone,
        }
