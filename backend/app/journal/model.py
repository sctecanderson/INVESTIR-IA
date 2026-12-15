"""Cabeçalho imutável, eventos append-only e PROJEÇÃO do estado da operação (replay determinístico).

O estado nunca é gravado: é sempre recalculado a partir dos eventos, validando cada um (transição, horário, preços).
Corrigir = anexar `CORRIGIDA` (com motivo) apontando o evento corrigido; o original permanece na trilha.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.journal import states as st
from app.journal.calc import LONG, SHORT, ContractSpec, JournalCosts, Result, compute_result
from app.journal.errors import JournalInputError, TransitionError
from app.journal.numbers import to_decimal

MAX_TEXT = 500
ENTRY_FIELDS = frozenset({"entry_price"})
EXIT_FIELDS = frozenset({"exit_price", "exit_reason"})


@dataclass(frozen=True)
class TradeHeader:
    """Registro imutável da intenção: o plano no momento do registro."""

    public_id: str
    symbol: str
    direction: str
    contracts: int
    spec: ContractSpec
    costs: JournalCosts
    planned_entry: Decimal | None = None
    planned_stop: Decimal | None = None
    planned_targets: tuple[Decimal, ...] = ()
    signal_id: str | None = None  # vínculo opcional e somente leitura com um sinal existente
    diverges_from_signal: bool = False  # direção diferente da do sinal vinculado
    strategy_label: str | None = None
    setup_note: str | None = None

    def __post_init__(self) -> None:
        if not self.public_id:
            raise JournalInputError("public_id é obrigatório")
        if self.direction not in (LONG, SHORT):
            raise JournalInputError("direction deve ser COMPRA ou VENDA")
        if self.spec.symbol != self.symbol:
            raise JournalInputError(f"contrato {self.spec.symbol} não corresponde ao símbolo {self.symbol}")
        if isinstance(self.contracts, bool) or not isinstance(self.contracts, int) or self.contracts < 1:
            raise JournalInputError("contracts deve ser inteiro >= 1")
        for name in ("planned_entry", "planned_stop"):
            v = getattr(self, name)
            if v is not None and (to_decimal(v) is None or v <= 0):
                raise JournalInputError(f"{name} deve ser positivo")
        if self.planned_entry is not None and self.planned_stop is not None:
            long = self.direction == LONG
            if (self.planned_stop >= self.planned_entry) if long else (self.planned_stop <= self.planned_entry):
                raise JournalInputError("stop planejado do lado errado da entrada planejada")
        if self.planned_entry is not None:
            for t in self.planned_targets:
                if t is None or to_decimal(t) is None or (t <= self.planned_entry if self.direction == LONG
                                                          else t >= self.planned_entry):
                    raise JournalInputError("alvo planejado do lado errado da entrada planejada")
        for name in ("strategy_label", "setup_note"):
            v = getattr(self, name)
            if v is not None and len(v) > MAX_TEXT:
                raise JournalInputError(f"{name} excede {MAX_TEXT} caracteres")


@dataclass(frozen=True)
class Event:
    type: str
    occurred_at: datetime  # horário INFORMADO (com fuso)
    payload: dict[str, Any] = field(default_factory=dict)
    id: int | None = None
    corrects: int | None = None  # id do evento corrigido (CORRIGIDA)
    reason: str | None = None  # obrigatório em CANCELADA e CORRIGIDA
    recorded_at: datetime | None = None  # horário do servidor (auditoria; as_of)


@dataclass(frozen=True)
class TradeView:
    header: TradeHeader
    state: str
    entry_price: Decimal | None
    entry_at: datetime | None
    exit_price: Decimal | None
    exit_at: datetime | None
    exit_reason: str | None
    result: Result | None  # só em ENCERRADA
    warnings: tuple[str, ...]
    corrections: int
    notes: tuple[str, ...]
    close_reason: str | None  # motivo do cancelamento/anulação
    registered_at: datetime
    last_event_at: datetime
    events: tuple[Event, ...]

    @property
    def in_pnl(self) -> bool:
        """Só operações ENCERRADAS entram no P&L (ANULADA e CANCELADA nunca)."""
        return self.state == st.ENCERRADA


def _aware(dt: Any, name: str) -> datetime:
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        raise JournalInputError(f"{name} deve ser datetime com fuso horário")
    return dt


def _price(payload: dict[str, Any], key: str) -> Decimal:
    d = to_decimal(payload.get(key))
    if d is None or d <= 0:
        raise JournalInputError(f"{key} deve ser um preço positivo")
    return d


def _reason(ev: Event, required: bool = True) -> str | None:
    r = (ev.reason or "").strip()
    if required and not r:
        raise JournalInputError(f"{ev.type} exige justificativa (reason)")
    if len(r) > MAX_TEXT:
        raise JournalInputError(f"reason excede {MAX_TEXT} caracteres")
    return r or None


def project(header: TradeHeader, events: list[Event], now: datetime | None = None) -> TradeView:
    """Reconstrói a operação a partir dos eventos, validando tudo. Lança JournalInputError/TransitionError."""
    if now is not None:
        _aware(now, "now")
    if not events:
        raise TransitionError("operação sem eventos")
    state: str | None = None
    entry_p = entry_at = exit_p = exit_at = exit_reason = close_reason = None
    notes: list[str] = []
    corrections = 0
    last_at: datetime | None = None
    registered_at: datetime | None = None
    by_id: dict[int, Event] = {}
    for ev in events:
        if ev.type not in st.EVENT_TYPES:
            raise JournalInputError(f"tipo de evento desconhecido: {ev.type}")
        at = _aware(ev.occurred_at, "occurred_at")
        if now is not None and at > now:
            raise JournalInputError(f"{ev.type}: horário no futuro")
        if last_at is not None and at < last_at and ev.type in st.STATE_EVENTS:
            raise JournalInputError(f"{ev.type}: horário anterior ao evento anterior")
        if registered_at is not None and at < registered_at:
            raise JournalInputError(f"{ev.type}: horário anterior ao registro")
        if ev.id is not None:
            by_id[ev.id] = ev

        if ev.type in st.STATE_EVENTS:
            state = st.next_state(state, ev.type)
            if ev.type == st.REGISTRADA:
                registered_at = at
            elif ev.type == st.EV_ABERTA:
                entry_p, entry_at = _price(ev.payload, "entry_price"), at
            elif ev.type == st.EV_ENCERRADA:
                exit_p, exit_at = _price(ev.payload, "exit_price"), at
                exit_reason = ev.payload.get("exit_reason")
                if exit_reason not in st.EXIT_REASONS:
                    raise JournalInputError(f"exit_reason deve ser um de {st.EXIT_REASONS}")
            else:  # CANCELADA (de PLANEJADA) ou ANULADA (de ABERTA): justificativa obrigatória
                close_reason = _reason(ev)
        elif ev.type == st.NOTA:
            raw = ev.payload.get("text")
            text = raw.strip() if isinstance(raw, str) else ""
            if not text or len(text) > MAX_TEXT:
                raise JournalInputError(f"nota deve ter 1..{MAX_TEXT} caracteres")
            notes.append(text)
        else:  # CORRIGIDA
            if state not in st.ANNOTATION_STATES[st.CORRIGIDA]:
                raise TransitionError(f"CORRIGIDA não é aceita em {state}")
            _reason(ev)
            target = by_id.get(ev.corrects) if ev.corrects is not None else None
            if target is None or target.type not in (st.EV_ABERTA, st.EV_ENCERRADA):
                raise JournalInputError("CORRIGIDA deve apontar para um evento ABERTA ou ENCERRADA existente")
            allowed = ENTRY_FIELDS if target.type == st.EV_ABERTA else EXIT_FIELDS
            keys = set(ev.payload)
            if not keys or not keys <= allowed:
                raise JournalInputError(f"correção de {target.type} só pode alterar {sorted(allowed)}")
            if "entry_price" in keys:
                entry_p = _price(ev.payload, "entry_price")
            if "exit_price" in keys:
                exit_p = _price(ev.payload, "exit_price")
            if "exit_reason" in keys:
                if ev.payload["exit_reason"] not in st.EXIT_REASONS:
                    raise JournalInputError(f"exit_reason deve ser um de {st.EXIT_REASONS}")
                exit_reason = ev.payload["exit_reason"]
            corrections += 1
        if ev.type in st.STATE_EVENTS:
            last_at = at

    assert state is not None and registered_at is not None
    if entry_at is not None and exit_at is not None and exit_at < entry_at:
        raise JournalInputError("saída anterior à entrada")

    result: Result | None = None
    warnings: list[str] = []
    if state == st.ENCERRADA:
        assert entry_p is not None and exit_p is not None
        result = compute_result(header.direction, entry_p, exit_p, header.contracts, header.spec, header.costs,
                                header.planned_stop)
        if exit_reason == "STOP" and result.net > 0:
            warnings.append("STOP_COM_RESULTADO_POSITIVO")
        if exit_reason == "ALVO" and result.net < 0:
            warnings.append("ALVO_COM_RESULTADO_NEGATIVO")
    if header.diverges_from_signal:
        warnings.append("DIVERGE_DO_SINAL")
    return TradeView(header, state, entry_p, entry_at, exit_p, exit_at, exit_reason, result, tuple(warnings),
                     corrections, tuple(notes), close_reason, registered_at,
                     max(e.occurred_at for e in events), tuple(events))
