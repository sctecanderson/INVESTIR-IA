"""Contratos da API do Diário de Operações (etapa 8.2, commit 3).

Entrada: estrita. Campos desconhecidos são recusados (`extra="forbid"`), nomes só em camelCase, tipos sem coerção
(`"3"` não vira 3; `true` não é preço), textos com limite. Os limites finos (4 casas decimais, lado do stop, transições)
são do serviço/domínio e viram 422/409 pelo tratador de erros.
Saída: valores monetários e preços SEMPRE como texto Decimal (nunca float), horários com fuso.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.journal import TradeView, states
from app.journal.digest import Digest
from app.journal.stats import Stats

Symbol = Literal["WIN", "WDO"]
Direction = Literal["COMPRA", "VENDA"]
State = Literal["PLANEJADA", "ABERTA", "ENCERRADA", "CANCELADA", "ANULADA"]
ExitReason = Literal["ALVO", "STOP", "MANUAL", "EXPIRACAO"]
GroupBy = Literal["symbol", "direction", "exitReason", "strategy"]

# Preço: texto Decimal (preferido) ou número JSON. bool nunca (StrictInt/StrictFloat recusam). A escala (≤ 4 casas) e o
# intervalo são conferidos pelo serviço antes de qualquer gravação.
Price = Annotated[StrictStr, StringConstraints(max_length=40)] | StrictInt | StrictFloat
Text500 = Annotated[StrictStr, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
SignalRef = Annotated[StrictStr, StringConstraints(pattern=r"^SIM-(WIN|WDO)-\d{5,}$")]


class In(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=False, extra="forbid", strict=False)


class Out(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


# ----------------------------------------------------------------------------- entrada

class CreateOperationIn(In):
    symbol: Symbol
    direction: Direction
    contracts: Annotated[StrictInt, Field(ge=1, le=10_000)]
    planned_entry: Price | None = None
    planned_stop: Price | None = None
    planned_targets: Annotated[list[Price], Field(max_length=10)] = Field(default_factory=list)
    signal_id: SignalRef | None = None
    strategy_label: Annotated[StrictStr, StringConstraints(max_length=500)] | None = None
    setup_note: Annotated[StrictStr, StringConstraints(max_length=500)] | None = None
    registered_at: AwareDatetime | None = None


class OpenIn(In):
    entry_price: Price
    occurred_at: AwareDatetime | None = None


class CloseIn(In):
    exit_price: Price
    exit_reason: ExitReason
    occurred_at: AwareDatetime | None = None


class CancelIn(In):
    reason: Text500
    occurred_at: AwareDatetime | None = None


class CorrectionIn(In):
    event_id: Annotated[StrictInt, Field(ge=1)]
    reason: Text500
    entry_price: Price | None = None
    exit_price: Price | None = None
    exit_reason: ExitReason | None = None
    occurred_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> CorrectionIn:
        if self.entry_price is None and self.exit_price is None and self.exit_reason is None:
            raise ValueError("informe ao menos um campo a corrigir (entryPrice, exitPrice ou exitReason)")
        return self


class NoteIn(In):
    text: Text500
    occurred_at: AwareDatetime | None = None


# ----------------------------------------------------------------------------- saída

class ContractOut(Out):
    symbol: str
    point_value: str
    tick: str
    homologated: bool
    status: str  # DEMONSTRACAO_NAO_HOMOLOGADA enquanto o contrato não for conferido


class CostsOut(Out):
    fee_per_contract_per_side: str
    spread_points: str
    slippage_ticks: str


class HeaderOut(Out):
    public_id: str
    symbol: str
    direction: str
    contracts: int
    planned_entry: str | None
    planned_stop: str | None
    planned_targets: list[str]
    signal_id: str | None
    diverges_from_signal: bool
    strategy_label: str | None
    setup_note: str | None
    contract: ContractOut
    costs: CostsOut
    mode: Literal["SIMULADO"] = "SIMULADO"


class ResultOut(Out):
    gross: str
    fees: str
    execution_cost: str
    costs_total: str
    net: str
    gross_points: str
    initial_risk: str | None
    r_multiple: str | None
    calc_version: str


class EventOut(Out):
    id: int | None
    type: str
    occurred_at: datetime
    recorded_at: datetime | None
    payload: dict[str, Any]
    corrects: int | None
    reason: str | None


class OperationOut(Out):
    header: HeaderOut
    state: State
    allowed_events: list[str]
    entry_price: str | None
    entry_at: datetime | None
    exit_price: str | None
    exit_at: datetime | None
    exit_reason: str | None
    result: ResultOut | None
    warnings: list[str]
    corrections: int
    notes: list[str]
    close_reason: str | None
    in_pnl: bool
    registered_at: datetime
    last_event_at: datetime
    events: list[EventOut] | None = None  # só no detalhe e nas respostas de escrita


class WriteOut(Out):
    operation: OperationOut
    event: EventOut
    replayed: bool


class OperationList(Out):
    data: list[OperationOut]
    total: int
    limit: int
    offset: int


class StatsOut(Out):
    n: int
    wins: int
    losses: int
    breakeven: int
    hit_rate: str | None
    avg_win: str | None
    avg_loss: str | None
    payoff: str | None
    expectancy: str | None
    profit_factor: str | None
    gross_total: str
    costs_total: str
    net_total: str
    max_drawdown: str
    max_consecutive_losses: int
    avg_r: str | None
    r_count: int
    distribution: dict[str, str] | None
    small_sample: bool
    min_sample: int
    open: int
    planned: int
    cancelled: int
    annulled: int
    corrected: int
    disclaimer: str


class FiltersOut(Out):
    symbol: str | None = None
    direction: str | None = None
    exit_reason: str | None = None
    strategy: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    as_of: datetime | None = None


class StatsResponse(Out):
    stats: StatsOut
    breakdown: dict[str, StatsOut] | None
    group_by: str | None
    filters: FiltersOut
    mode: Literal["SIMULADO"] = "SIMULADO"


class DailyOut(Out):
    date: str
    n: int
    net: str


class PatternOut(Out):
    code: str
    text: str
    detail: dict[str, Any]


class DigestOut(Out):
    week: str
    start: datetime
    end: datetime
    stats: StatsOut
    previous_stats: StatsOut
    net_delta: str
    daily: list[DailyOut]
    best_trade: dict[str, str] | None
    worst_trade: dict[str, str] | None
    open_at_week_end: int
    annulled_in_week: int
    cancelled_in_week: int
    corrections_in_week: int
    patterns: list[PatternOut]
    patterns_suppressed: bool
    summary_lines: list[str]
    disclaimer: str
    mode: Literal["SIMULADO"] = "SIMULADO"


class ErrorBody(Out):
    code: str
    message: str
    details: list[dict[str, str]] | None = None


class ErrorOut(Out):
    error: ErrorBody


# ----------------------------------------------------------------------------- conversão domínio → saída

def stats_out(s: Stats) -> StatsOut:
    return StatsOut.model_validate(s.to_dict())


def digest_out(d: Digest) -> DigestOut:
    raw = d.to_dict()
    raw["stats"] = stats_out(d.stats)
    raw["previous_stats"] = stats_out(d.previous_stats)
    return DigestOut.model_validate(raw)


def operation_out(v: TradeView, *, events: bool = False) -> OperationOut:
    h = v.header
    return OperationOut(
        header=HeaderOut(
            public_id=h.public_id, symbol=h.symbol, direction=h.direction, contracts=h.contracts,
            planned_entry=_s(h.planned_entry), planned_stop=_s(h.planned_stop),
            planned_targets=[_s(t) or "" for t in h.planned_targets], signal_id=h.signal_id,
            diverges_from_signal=h.diverges_from_signal, strategy_label=h.strategy_label, setup_note=h.setup_note,
            contract=ContractOut.model_validate(h.spec.snapshot()),
            costs=CostsOut.model_validate(h.costs.snapshot()),
        ),
        state=v.state,  # type: ignore[arg-type]
        allowed_events=list(states.allowed_events(v.state)),
        entry_price=_s(v.entry_price), entry_at=v.entry_at, exit_price=_s(v.exit_price), exit_at=v.exit_at,
        exit_reason=v.exit_reason,
        result=ResultOut.model_validate(v.result.to_dict()) if v.result else None,
        warnings=list(v.warnings), corrections=v.corrections, notes=list(v.notes), close_reason=v.close_reason,
        in_pnl=v.in_pnl, registered_at=v.registered_at, last_event_at=v.last_event_at,
        events=[event_out(e) for e in v.events] if events else None,
    )


def event_out(e: Any) -> EventOut:
    return EventOut(id=e.id, type=e.type, occurred_at=e.occurred_at, recorded_at=e.recorded_at,
                    payload={to_camel(k): v for k, v in e.payload.items()}, corrects=e.corrects, reason=e.reason)


def _s(v: Any) -> str | None:
    """Preço como texto Decimal simples, sem notação científica nem zeros à direita (`128000`, `0.5`)."""
    return None if v is None else format(v.normalize(), "f")
