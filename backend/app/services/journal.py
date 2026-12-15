"""Persistência do Diário de Operações (etapa 8.2, commit 2): PostgreSQL, append-only, idempotente e concorrente.

O domínio (`app.journal`, puro) decide o que é válido; este módulo só guarda e recarrega. O estado NUNCA é gravado:
é sempre `project(cabeçalho, eventos)`. Antes de inserir qualquer evento, o serviço projeta o histórico COM o novo
evento; se o domínio recusar, nada é gravado.

Regras:
- cada função é UMA unidade de trabalho: faz commit no sucesso e rollback em qualquer falha (a sessão recebida é
  usada só por ela). Nada é parcialmente gravado;
- concorrência: toda escrita numa operação começa com `SELECT … FOR UPDATE` do cabeçalho (o trigger de imutabilidade
  só proíbe UPDATE/DELETE, não o lock), então escritas na MESMA operação são serializadas e cada uma valida contra o
  histórico já confirmado. Em operações diferentes não há bloqueio entre si. Os índices únicos do banco são a
  segunda barreira (valem mesmo para quem não passa por aqui);
- idempotência: `request_id` (≤ 80 caracteres) + hash canônico do conteúdo. Mesma chave e mesmo conteúdo ⇒ devolve o
  resultado original (`replayed=True`), sem novo evento; mesma chave com conteúdo diferente ⇒ `IdempotencyConflict`.
  `occurred_at` entra no hash só quando informado explicitamente (o padrão é o relógio do servidor);
- o serviço só ESCREVE em `journal_*`. A leitura de `signals` é um único SELECT (vínculo opcional e somente leitura);
- sem IA, sem rede, sem corretora, sem Risk Engine (a ponte para ele continua em `services/journal_risk.py`).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.backtest import costs as bt_costs
from app.config import Settings
from app.db.models import JournalEvent, JournalTrade, Signal
from app.journal import ContractSpec, Event, JournalCosts, JournalInputError, TradeHeader, TradeView, project, states
from app.journal.numbers import to_decimal

TradeRef = int | str  # id numérico ou public_id (DIA-WIN-00001)

MAX_REQUEST_ID = 80
MAX_CONTRACTS = 10_000
PRICE_SCALE = Decimal("0.0001")  # Numeric(14,4) no banco: nada é arredondado em silêncio
PRICE_LIMIT = Decimal(10) ** 10
PLACEHOLDER_ID = "DIA-PENDENTE"

PAYLOAD_KEYS: dict[str, frozenset[str]] = {
    states.REGISTRADA: frozenset(),
    states.EV_ABERTA: frozenset({"entry_price"}),
    states.EV_ENCERRADA: frozenset({"exit_price", "exit_reason"}),
    states.EV_CANCELADA: frozenset(),
    states.CORRIGIDA: frozenset({"entry_price", "exit_price", "exit_reason"}),
    states.NOTA: frozenset({"text"}),
}


class TradeNotFound(LookupError):
    """Operação inexistente (ou ainda não registrada na data `as_of`)."""


class IdempotencyConflict(JournalInputError):
    """Mesmo `request_id` reutilizado com conteúdo diferente."""


@dataclass(frozen=True)
class Outcome:
    """Resultado de uma escrita: operação projetada, evento gravado e se foi uma repetição idempotente."""

    view: TradeView
    event: Event
    replayed: bool = False


# ----------------------------------------------------------------------------- configuração e normalização

def costs_from_settings(settings: Settings) -> JournalCosts:
    return JournalCosts(
        settings.journal_fee_per_contract_per_side, settings.journal_spread_points, settings.journal_slippage_ticks
    )


def demo_spec(symbol: str) -> ContractSpec:
    """Contrato de DEMONSTRAÇÃO (mesmos valores do backtest), sempre marcado como não homologado."""
    spec = {"WIN": bt_costs.WIN, "WDO": bt_costs.WDO}.get(symbol)
    if spec is None:
        raise JournalInputError("symbol deve ser WIN ou WDO")
    return ContractSpec(symbol, Decimal(str(spec.point_value)), Decimal(str(spec.tick)), homologated=False)


def _now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(UTC)


def _dstr(d: Decimal) -> str:
    return format(d.normalize(), "f")


def _price(name: str, v: Any) -> Decimal:
    d = to_decimal(v)
    if d is None or d <= 0:
        raise JournalInputError(f"{name} deve ser um preço positivo")
    if d >= PRICE_LIMIT:  # antes do quantize: expoentes enormes estourariam o contexto Decimal (InvalidOperation)
        raise JournalInputError(f"{name} fora do intervalo aceito")
    if d != d.quantize(PRICE_SCALE):
        raise JournalInputError(f"{name} aceita no máximo 4 casas decimais")
    return d


def _request_id(v: str | None) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str) or not v.strip() or len(v) > MAX_REQUEST_ID:
        raise JournalInputError(f"request_id deve ter 1..{MAX_REQUEST_ID} caracteres")
    return v


def _digest(obj: dict[str, Any]) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat() if dt is not None else None


def _payload(type_: str, payload: dict[str, Any] | None) -> dict[str, Any]:
    """Valida as chaves (nada fora do contrato é gravado) e normaliza preços como texto Decimal."""
    payload = dict(payload or {})
    extra = set(payload) - PAYLOAD_KEYS[type_]
    if extra:
        raise JournalInputError(f"{type_}: campos não aceitos {sorted(extra)}")
    out: dict[str, Any] = {}
    for k, v in payload.items():
        if k.endswith("_price"):
            out[k] = _dstr(_price(k, v))
        elif k == "text":
            if not isinstance(v, str):
                raise JournalInputError("text deve ser texto")
            out[k] = v.strip()
        else:
            out[k] = v
    return out


# ----------------------------------------------------------------------------- linhas ⇄ domínio

def _header(t: JournalTrade) -> TradeHeader:
    s, c = t.spec, t.costs
    return TradeHeader(
        public_id=t.public_id,
        symbol=t.symbol,
        direction=t.direction,
        contracts=t.contracts,
        spec=ContractSpec(s["symbol"], Decimal(s["point_value"]), Decimal(s["tick"]), s.get("homologated") == "true"),
        costs=JournalCosts(
            Decimal(c["fee_per_contract_per_side"]), Decimal(c["spread_points"]), Decimal(c["slippage_ticks"])
        ),
        planned_entry=t.planned_entry,
        planned_stop=t.planned_stop,
        planned_targets=tuple(Decimal(x) for x in t.planned_targets),
        signal_id=t.signal_public_id,
        diverges_from_signal=t.diverges_from_signal,
        strategy_label=t.strategy_label,
        setup_note=t.setup_note,
    )


def _event(e: JournalEvent) -> Event:
    return Event(
        type=e.type,
        occurred_at=e.occurred_at,
        payload=dict(e.payload),
        id=e.id,
        corrects=e.corrects_event_id,
        reason=e.reason,
        recorded_at=e.recorded_at,
    )


def _event_row(
    trade_id: int,
    type_: str,
    occurred_at: datetime,
    payload: dict[str, Any],
    *,
    corrects: int | None = None,
    reason: str | None = None,
    request_id: str | None = None,
    request_hash: str | None = None,
    snapshot: dict[str, Any] | None = None,
) -> JournalEvent:
    return JournalEvent(
        trade_id=trade_id, type=type_, occurred_at=occurred_at, payload=payload, corrects_event_id=corrects,
        reason=reason, request_id=request_id, request_hash=request_hash, result_snapshot=snapshot,
    )


def _project(t: JournalTrade, events: Sequence[JournalEvent], extra: Event | None = None,
             now: datetime | None = None) -> TradeView:
    evs = [_event(e) for e in events] + ([extra] if extra is not None else [])
    return project(_header(t), evs, now)


def _events_of(db: Session, trade_id: int, as_of: datetime | None = None) -> list[JournalEvent]:
    q = select(JournalEvent).where(JournalEvent.trade_id == trade_id)
    if as_of is not None:
        q = q.where(JournalEvent.recorded_at <= as_of)
    return list(db.execute(q.order_by(JournalEvent.id)).scalars())


def _trade_row(db: Session, ref: TradeRef, *, lock: bool = False) -> JournalTrade:
    col = JournalTrade.id if isinstance(ref, int) and not isinstance(ref, bool) else JournalTrade.public_id
    q = select(JournalTrade).where(col == ref)
    if lock:
        q = q.with_for_update()
    t = db.execute(q).scalar_one_or_none()
    if t is None:
        raise TradeNotFound(f"operação {ref} não encontrada")
    return t


# ----------------------------------------------------------------------------- leitura

def load_view(db: Session, ref: TradeRef, *, as_of: datetime | None = None) -> TradeView:
    """Operação projetada. `as_of` reproduz o estado conhecido naquele instante (por horário de GRAVAÇÃO)."""
    t = _trade_row(db, ref)
    events = _events_of(db, t.id, as_of)
    if not events:
        raise TradeNotFound(f"operação {ref} não existia em {as_of}")
    return _project(t, events)


def get_trade(db: Session, ref: TradeRef, *, as_of: datetime | None = None) -> TradeView:
    return load_view(db, ref, as_of=as_of)


def load_views(db: Session, *, symbol: str | None = None, state: str | None = None,
               as_of: datetime | None = None) -> list[TradeView]:
    """Todas as operações (ordem de registro), projetadas. Filtros opcionais por símbolo e estado."""
    q = select(JournalTrade).order_by(JournalTrade.id)
    if symbol is not None:
        q = q.where(JournalTrade.symbol == symbol)
    trades = list(db.execute(q).scalars())
    if not trades:
        return []
    eq = select(JournalEvent).where(JournalEvent.trade_id.in_([t.id for t in trades]))
    if as_of is not None:
        eq = eq.where(JournalEvent.recorded_at <= as_of)
    by_trade: dict[int, list[JournalEvent]] = {}
    for e in db.execute(eq.order_by(JournalEvent.trade_id, JournalEvent.id)).scalars():
        by_trade.setdefault(e.trade_id, []).append(e)
    views = [_project(t, by_trade[t.id]) for t in trades if t.id in by_trade]
    return [v for v in views if state is None or v.state == state]


list_trades = load_views


# ----------------------------------------------------------------------------- criação

def _link_signal(db: Session, signal_id: str, symbol: str, direction: str) -> bool:
    """Vínculo opcional e SOMENTE LEITURA: devolve True se a direção diverge da do sinal."""
    row = db.execute(select(Signal.symbol, Signal.direction).where(Signal.public_id == signal_id)).first()
    if row is None:
        raise JournalInputError(f"sinal {signal_id} não encontrado")
    if row.symbol != symbol:
        raise JournalInputError(f"sinal {signal_id} é de {row.symbol}, não de {symbol}")
    return bool(row.direction != direction)


def _replay_trade(db: Session, rid: str, digest: str) -> Outcome | None:
    t = db.execute(select(JournalTrade).where(JournalTrade.request_id == rid)).scalar_one_or_none()
    if t is None:
        return None
    if t.request_hash != digest:
        raise IdempotencyConflict(f"request_id {rid!r} já foi usado com outro conteúdo")
    events = _events_of(db, t.id)
    return Outcome(_project(t, events), _event(events[0]), replayed=True)


def create_trade(
    db: Session,
    *,
    symbol: str,
    direction: str,
    contracts: int,
    planned_entry: Any = None,
    planned_stop: Any = None,
    planned_targets: Sequence[Any] = (),
    signal_id: str | None = None,
    strategy_label: str | None = None,
    setup_note: str | None = None,
    registered_at: datetime | None = None,
    spec: ContractSpec | None = None,
    costs: JournalCosts | None = None,
    request_id: str | None = None,
    now: datetime | None = None,
) -> Outcome:
    """Registra a operação (cabeçalho + evento REGISTRADA) numa única transação."""
    try:
        return _create_trade(db, symbol, direction, contracts, planned_entry, planned_stop, planned_targets,
                             signal_id, strategy_label, setup_note, registered_at, spec, costs, request_id, now)
    except IntegrityError:
        db.rollback()
        rid = _request_id(request_id)
        if rid is not None:  # corrida de duas criações com a mesma chave: a perdedora vira repetição
            replay = _replay_trade(db, rid, _create_digest(
                symbol, direction, contracts, planned_entry, planned_stop, planned_targets, signal_id,
                strategy_label, setup_note, registered_at, spec, costs))
            if replay is not None:
                db.rollback()
                return replay
        raise
    except BaseException:
        db.rollback()
        raise


def _create_digest(symbol: Any, direction: Any, contracts: Any, planned_entry: Any, planned_stop: Any,
                   planned_targets: Sequence[Any], signal_id: Any, strategy_label: Any, setup_note: Any,
                   registered_at: datetime | None, spec: ContractSpec | None, costs: JournalCosts | None) -> str:
    def dec(v: Any) -> str | None:
        d = to_decimal(v)
        if d is None:
            return None if v is None else str(v)
        try:
            return _dstr(d)
        except ArithmeticError:  # expoente extremo: o hash usa o texto; a validação logo adiante recusa o valor
            return str(v)

    return _digest({
        "op": "create", "symbol": symbol, "direction": direction, "contracts": contracts,
        "planned_entry": dec(planned_entry), "planned_stop": dec(planned_stop),
        "planned_targets": [dec(t) for t in planned_targets], "signal_id": signal_id,
        "strategy_label": strategy_label, "setup_note": setup_note, "registered_at": _iso(registered_at),
        "spec": spec.snapshot() if spec else None, "costs": costs.snapshot() if costs else None,
    })


def _create_trade(db: Session, symbol: str, direction: str, contracts: int, planned_entry: Any, planned_stop: Any,
                  planned_targets: Sequence[Any], signal_id: str | None, strategy_label: str | None,
                  setup_note: str | None, registered_at: datetime | None, spec: ContractSpec | None,
                  costs: JournalCosts | None, request_id: str | None, now: datetime | None) -> Outcome:
    rid = _request_id(request_id)
    digest = _create_digest(symbol, direction, contracts, planned_entry, planned_stop, planned_targets, signal_id,
                            strategy_label, setup_note, registered_at, spec, costs)
    if rid is not None:
        replay = _replay_trade(db, rid, digest)
        if replay is not None:
            db.rollback()
            return replay
    clock = _now(now)
    spec = spec or demo_spec(symbol)
    costs = costs or JournalCosts()
    if isinstance(contracts, bool) or not isinstance(contracts, int) or not 1 <= contracts <= MAX_CONTRACTS:
        raise JournalInputError(f"contracts deve ser inteiro entre 1 e {MAX_CONTRACTS}")
    entry = _price("planned_entry", planned_entry) if planned_entry is not None else None
    stop = _price("planned_stop", planned_stop) if planned_stop is not None else None
    targets = tuple(_price("alvo planejado", t) for t in planned_targets)
    diverges = _link_signal(db, signal_id, symbol, direction) if signal_id is not None else False
    # o domínio valida tudo (lado do stop/alvos, textos, contrato×símbolo) antes de qualquer escrita
    draft = TradeHeader(PLACEHOLDER_ID, symbol, direction, contracts, spec, costs, entry, stop, targets, signal_id,
                        diverges, strategy_label, setup_note)
    reg_at = registered_at if registered_at is not None else clock
    project(draft, [Event(states.REGISTRADA, reg_at)], clock)

    row = JournalTrade(
        symbol=symbol, direction=direction, contracts=contracts, planned_entry=entry, planned_stop=stop,
        planned_targets=[_dstr(t) for t in targets], signal_public_id=signal_id, diverges_from_signal=diverges,
        strategy_label=strategy_label, setup_note=setup_note, spec=spec.snapshot(), costs=costs.snapshot(),
        mode="SIMULADO", request_id=rid, request_hash=digest if rid is not None else None,
    )
    db.add(row)
    db.flush()
    db.refresh(row)  # public_id é coluna gerada
    ev = _event_row(row.id, states.REGISTRADA, reg_at, {})
    db.add(ev)
    db.flush()
    db.commit()
    view = _project(row, [ev])
    return Outcome(view, _event(ev))


# ----------------------------------------------------------------------------- eventos

def append_event(
    db: Session,
    ref: TradeRef,
    type_: str,
    *,
    payload: dict[str, Any] | None = None,
    occurred_at: datetime | None = None,
    reason: str | None = None,
    corrects: int | None = None,
    request_id: str | None = None,
    now: datetime | None = None,
) -> Outcome:
    """Anexa UM evento à operação (única porta de escrita de eventos). Tudo ou nada."""
    try:
        return _append(db, ref, type_, payload, occurred_at, reason, corrects, request_id, now)
    except BaseException:
        db.rollback()
        raise


def _append(db: Session, ref: TradeRef, type_: str, payload: dict[str, Any] | None, occurred_at: datetime | None,
            reason: str | None, corrects: int | None, request_id: str | None, now: datetime | None) -> Outcome:
    if type_ not in PAYLOAD_KEYS or type_ == states.REGISTRADA:
        raise JournalInputError(f"tipo de evento não aceito aqui: {type_}")
    rid = _request_id(request_id)
    if corrects is not None and (isinstance(corrects, bool) or not isinstance(corrects, int)):
        raise JournalInputError("corrects deve ser o id (inteiro) do evento corrigido")
    if (type_ == states.CORRIGIDA) != (corrects is not None):
        raise JournalInputError("somente CORRIGIDA aponta um evento, e CORRIGIDA sempre aponta")
    body = _payload(type_, payload)
    reason = reason.strip() if isinstance(reason, str) else reason
    digest = _digest({"op": "event", "type": type_, "payload": body, "reason": reason or None,
                      "corrects": corrects, "occurred_at": _iso(occurred_at)})
    trade = _trade_row(db, ref, lock=True)  # serializa as escritas desta operação
    if rid is not None:
        prior = db.execute(
            select(JournalEvent).where(JournalEvent.trade_id == trade.id, JournalEvent.request_id == rid)
        ).scalar_one_or_none()
        if prior is not None:
            if prior.request_hash != digest:
                raise IdempotencyConflict(f"request_id {rid!r} já foi usado com outro conteúdo")
            db.rollback()
            return Outcome(load_view(db, trade.id), _event(prior), replayed=True)
    clock = _now(now)
    existing = _events_of(db, trade.id)
    new = Event(type_, occurred_at if occurred_at is not None else clock, body, None, corrects, reason or None)
    view = _project(trade, existing, new, clock)  # o domínio valida transição, horários e preços
    snapshot = (view.result.to_dict() if view.result is not None
                and type_ in (states.EV_ENCERRADA, states.CORRIGIDA) else None)
    row = _event_row(trade.id, type_, new.occurred_at, body, corrects=corrects, reason=reason or None,
                     request_id=rid, request_hash=digest if rid is not None else None, snapshot=snapshot)
    db.add(row)
    db.flush()
    db.commit()
    return Outcome(load_view(db, trade.id), _event(row))


def open_trade(db: Session, ref: TradeRef, entry_price: Any, *, occurred_at: datetime | None = None,
               request_id: str | None = None, now: datetime | None = None) -> Outcome:
    return append_event(db, ref, states.EV_ABERTA, payload={"entry_price": entry_price}, occurred_at=occurred_at,
                        request_id=request_id, now=now)


def close_trade(db: Session, ref: TradeRef, exit_price: Any, exit_reason: str, *,
                occurred_at: datetime | None = None, request_id: str | None = None,
                now: datetime | None = None) -> Outcome:
    return append_event(db, ref, states.EV_ENCERRADA,
                        payload={"exit_price": exit_price, "exit_reason": exit_reason}, occurred_at=occurred_at,
                        request_id=request_id, now=now)


def cancel_trade(db: Session, ref: TradeRef, reason: str, *, occurred_at: datetime | None = None,
                 request_id: str | None = None, now: datetime | None = None) -> Outcome:
    """PLANEJADA → CANCELADA ("não entrei") ou ABERTA → ANULADA (lançamento indevido); justificativa obrigatória."""
    return append_event(db, ref, states.EV_CANCELADA, reason=reason, occurred_at=occurred_at,
                        request_id=request_id, now=now)


def correct_event(db: Session, ref: TradeRef, event_id: int, *, reason: str, entry_price: Any = None,
                  exit_price: Any = None, exit_reason: str | None = None, occurred_at: datetime | None = None,
                  request_id: str | None = None, now: datetime | None = None) -> Outcome:
    """Anexa CORRIGIDA apontando o evento ABERTA/ENCERRADA; o original permanece intacto na trilha."""
    fields = {k: v for k, v in (("entry_price", entry_price), ("exit_price", exit_price),
                                ("exit_reason", exit_reason)) if v is not None}
    return append_event(db, ref, states.CORRIGIDA, payload=fields, reason=reason, corrects=event_id,
                        occurred_at=occurred_at, request_id=request_id, now=now)


def add_note(db: Session, ref: TradeRef, text: str, *, occurred_at: datetime | None = None,
             request_id: str | None = None, now: datetime | None = None) -> Outcome:
    return append_event(db, ref, states.NOTA, payload={"text": text}, occurred_at=occurred_at,
                        request_id=request_id, now=now)
