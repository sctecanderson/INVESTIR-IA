"""Ponte SOMENTE-LEITURA entre sinais existentes e o Risk Engine (etapa 8.1).

Lê um sinal com SELECT e entrega um plano ao Risk Engine. Não escreve em nenhuma tabela, não altera sinais nem
estados, não chama a rede nem a IA e não executa ordens. As especificações de contrato abaixo são de DEMONSTRAÇÃO
(as mesmas do backtest): conferir com a B3/corretora antes de qualquer uso real.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtest.costs import WDO, WIN
from app.config import Settings
from app.db.models import Signal
from app.risk import ClosedTrade, ContractSpec, Decision, OrderPlan, RiskParams, evaluate

# homologated=False: especificações de DEMONSTRAÇÃO, NÃO homologadas para uso real (B3/corretora não conferidas)
DEMO_SPECS: dict[str, ContractSpec] = {
    s.symbol: ContractSpec(s.symbol, Decimal(str(s.point_value)), Decimal(str(s.tick)), homologated=False)
    for s in (WIN, WDO)
}


def params_from_settings(cfg: Settings) -> RiskParams:
    return RiskParams(
        capital=Decimal(str(cfg.risk_capital_brl)), risk_per_trade_pct=Decimal(str(cfg.risk_per_trade_pct)),
        max_daily_loss_pct=Decimal(str(cfg.risk_max_daily_loss_pct)), stop_cooldown_minutes=cfg.risk_stop_cooldown_min,
        max_contracts=cfg.risk_max_contracts, max_drawdown_pct=Decimal(str(cfg.risk_max_drawdown_pct)),
        blocked_regimes=frozenset(cfg.risk_blocked_regimes),
    )


def plan_from_signal(sig: Signal) -> OrderPlan:
    return OrderPlan.of(sig.symbol, sig.direction, sig.reference_price, sig.stop, list(sig.targets))


def evaluate_signal(
    db: Session,
    public_id: str,
    params: RiskParams,
    trades: list[ClosedTrade],
    now: datetime,
    *,
    requested_contracts: int | None = None,
) -> Decision:
    """Avalia um sinal existente. Lança LookupError se o sinal ou a especificação do contrato não existir."""
    sig = db.scalar(select(Signal).where(Signal.public_id == public_id))
    if sig is None:
        raise LookupError(f"sinal {public_id} não encontrado")
    spec = DEMO_SPECS.get(sig.symbol)
    if spec is None:
        raise LookupError(f"sem especificação de contrato para {sig.symbol}")
    return evaluate(
        plan_from_signal(sig), spec, params, trades, now,
        regime=sig.regime, signal_status=sig.status, requested_contracts=requested_contracts,
    )
