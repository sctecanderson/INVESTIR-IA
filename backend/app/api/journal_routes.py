"""API do Diário de Operações (etapa 8.2, commit 3). Registro MANUAL e SIMULADO; sem ordens, sem corretora, sem IA.

Tudo passa por `app/services/journal.py` (persistência) e pelo domínio puro (`app/journal`) para estatísticas e resumo.
A API só tem GET e POST: não existe rota que edite ou apague (append-only). Cada escrita aceita o cabeçalho
`Idempotency-Key` (≤ 80 caracteres): repetir o MESMO pedido devolve o resultado original (200 +
`Idempotent-Replayed: true`) sem gravar de novo; reutilizar a chave com conteúdo diferente é 409.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Response
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.api import journal_errors as err
from app.api import journal_schemas as js
from app.api.routes import get_db, get_runner
from app.config import Settings
from app.journal import TradeView, states
from app.journal.digest import DigestParams, week_of, weekly_digest
from app.journal.errors import JournalInputError
from app.journal.stats import BY_DIRECTION, BY_EXIT_REASON, BY_STRATEGY, BY_SYMBOL, breakdown, compute_stats, select
from app.services import journal as svc
from app.services.runner import Runner

router = APIRouter(prefix=err.PREFIX, tags=["journal"])

ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": js.ErrorOut, "description": "Operação inexistente."},
    409: {"model": js.ErrorOut, "description": "Transição inválida, conflito ou chave de idempotência reutilizada."},
    422: {"model": js.ErrorOut, "description": "Entrada inválida."},
    503: {"model": js.ErrorOut, "description": "Banco indisponível."},
}
OperationId = Annotated[str, Path(pattern=r"^DIA-(WIN|WDO)-\d{5,}$", description="Identificador público (DIA-WIN-00001)")]
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=svc.MAX_REQUEST_ID,
                                       description="Chave de idempotência (≤ 80 caracteres)")]
GROUPS = {"symbol": BY_SYMBOL, "direction": BY_DIRECTION, "exitReason": BY_EXIT_REASON, "strategy": BY_STRATEGY}


def get_settings(runner: Runner = Depends(get_runner)) -> Settings:
    return runner.settings


@dataclass
class Filters:
    symbol: js.Symbol | None = None
    state: js.State | None = None
    direction: js.Direction | None = None
    exit_reason: js.ExitReason | None = None
    strategy: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    as_of: datetime | None = None


def filters(
    symbol: Annotated[js.Symbol | None, Query()] = None,
    state: Annotated[js.State | None, Query()] = None,
    direction: Annotated[js.Direction | None, Query()] = None,
    exit_reason: Annotated[js.ExitReason | None, Query(alias="exitReason")] = None,
    strategy: Annotated[str | None, Query(max_length=500)] = None,
    start: Annotated[AwareDatetime | None, Query(description="Início do período (inclusivo), com fuso")] = None,
    end: Annotated[AwareDatetime | None, Query(description="Fim do período (exclusivo), com fuso")] = None,
    as_of: Annotated[AwareDatetime | None, Query(alias="asOf", description="Estado conhecido naquele instante")] = None,
) -> Filters:
    if start is not None and end is not None and start >= end:
        raise err.ApiError(422, "INVALID_PERIOD", "start deve ser anterior a end.")
    return Filters(symbol, state, direction, exit_reason, strategy, start, end, as_of)


def _selected(db: Session, f: Filters, *, with_state: bool = True) -> list[TradeView]:
    views = svc.load_views(db, symbol=f.symbol, state=f.state if with_state else None, as_of=f.as_of)
    # período: pelo horário de SAÍDA nas encerradas e de REGISTRO nas demais (regra do domínio)
    return select(views, symbol=f.symbol, direction=f.direction, exit_reason=f.exit_reason, strategy=f.strategy,
                  start=f.start, end=f.end)


def _write(out: svc.Outcome, response: Response, *, created: bool) -> js.WriteOut:
    if out.replayed:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    else:
        response.status_code = 201 if created else 200
    return js.WriteOut(operation=js.operation_out(out.view, events=True), event=js.event_out(out.event),
                       replayed=out.replayed)


# ----------------------------------------------------------------------------- escrita

@router.post("/operations", response_model=js.WriteOut, status_code=201, responses=ERRORS,
             summary="Registra uma operação (PLANEJADA)")
def create_operation(body: js.CreateOperationIn, response: Response, idempotency_key: IdemKey = None,
                     db: Session = Depends(get_db), cfg: Settings = Depends(get_settings)) -> js.WriteOut:
    out = err.guarded(lambda: svc.create_trade(
        db, symbol=body.symbol, direction=body.direction, contracts=body.contracts,
        planned_entry=body.planned_entry, planned_stop=body.planned_stop, planned_targets=list(body.planned_targets),
        signal_id=body.signal_id, strategy_label=body.strategy_label, setup_note=body.setup_note,
        registered_at=body.registered_at, costs=svc.costs_from_settings(cfg), request_id=idempotency_key))
    return _write(out, response, created=True)


@router.post("/operations/{operation_id}/open", response_model=js.WriteOut, responses=ERRORS,
             summary="Informa a entrada (PLANEJADA → ABERTA)")
def open_operation(operation_id: OperationId, body: js.OpenIn, response: Response, idempotency_key: IdemKey = None,
                   db: Session = Depends(get_db)) -> js.WriteOut:
    out = err.guarded(lambda: svc.open_trade(db, operation_id, body.entry_price, occurred_at=body.occurred_at,
                                             request_id=idempotency_key))
    return _write(out, response, created=True)


@router.post("/operations/{operation_id}/close", response_model=js.WriteOut, responses=ERRORS,
             summary="Informa a saída (ABERTA → ENCERRADA)")
def close_operation(operation_id: OperationId, body: js.CloseIn, response: Response, idempotency_key: IdemKey = None,
                    db: Session = Depends(get_db)) -> js.WriteOut:
    out = err.guarded(lambda: svc.close_trade(db, operation_id, body.exit_price, body.exit_reason,
                                              occurred_at=body.occurred_at, request_id=idempotency_key))
    return _write(out, response, created=True)


@router.post("/operations/{operation_id}/cancel", response_model=js.WriteOut, responses=ERRORS,
             summary="Cancela (PLANEJADA → CANCELADA) ou anula lançamento indevido (ABERTA → ANULADA)")
def cancel_operation(operation_id: OperationId, body: js.CancelIn, response: Response, idempotency_key: IdemKey = None,
                     db: Session = Depends(get_db)) -> js.WriteOut:
    out = err.guarded(lambda: svc.cancel_trade(db, operation_id, body.reason, occurred_at=body.occurred_at,
                                               request_id=idempotency_key))
    return _write(out, response, created=True)


@router.post("/operations/{operation_id}/corrections", response_model=js.WriteOut, responses=ERRORS,
             summary="Corrige um evento ABERTA/ENCERRADA sem apagá-lo (anexa CORRIGIDA)")
def correct_operation(operation_id: OperationId, body: js.CorrectionIn, response: Response,
                      idempotency_key: IdemKey = None, db: Session = Depends(get_db)) -> js.WriteOut:
    out = err.guarded(lambda: svc.correct_event(
        db, operation_id, body.event_id, reason=body.reason, entry_price=body.entry_price,
        exit_price=body.exit_price, exit_reason=body.exit_reason, occurred_at=body.occurred_at,
        request_id=idempotency_key))
    return _write(out, response, created=True)


@router.post("/operations/{operation_id}/notes", response_model=js.WriteOut, responses=ERRORS,
             summary="Anexa uma nota (não muda o estado)")
def note_operation(operation_id: OperationId, body: js.NoteIn, response: Response, idempotency_key: IdemKey = None,
                   db: Session = Depends(get_db)) -> js.WriteOut:
    out = err.guarded(lambda: svc.add_note(db, operation_id, body.text, occurred_at=body.occurred_at,
                                           request_id=idempotency_key))
    return _write(out, response, created=True)


# ----------------------------------------------------------------------------- leitura

@router.get("/operations", response_model=js.OperationList, responses=ERRORS, summary="Lista operações (filtros e paginação)")
def list_operations(
    f: Filters = Depends(filters),
    sort: Annotated[Literal["recent", "oldest"], Query(description="recent = mais novas primeiro")] = "recent",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> js.OperationList:
    views = err.guarded(lambda: _selected(db, f))
    if sort == "recent":
        views = views[::-1]
    page = views[offset: offset + limit]
    return js.OperationList(data=[js.operation_out(v) for v in page], total=len(views), limit=limit, offset=offset)


@router.get("/operations/{operation_id}", response_model=js.OperationOut, responses=ERRORS,
            summary="Detalhe da operação, com a trilha completa de eventos")
def get_operation(operation_id: OperationId,
                  as_of: Annotated[AwareDatetime | None, Query(alias="asOf")] = None,
                  db: Session = Depends(get_db)) -> js.OperationOut:
    view = err.guarded(lambda: svc.get_trade(db, operation_id, as_of=as_of))
    return js.operation_out(view, events=True)


@router.get("/stats", response_model=js.StatsResponse, responses=ERRORS,
            summary="Estatísticas descritivas das operações ENCERRADAS (ANULADAS e CANCELADAS ficam de fora do P&L)")
def stats(f: Filters = Depends(filters),
          group_by: Annotated[js.GroupBy | None, Query(alias="groupBy")] = None,
          db: Session = Depends(get_db), cfg: Settings = Depends(get_settings)) -> js.StatsResponse:
    def run() -> js.StatsResponse:
        views = _selected(db, f, with_state=False)  # `state` não restringe: as contagens por estado são da amostra
        groups = ({k: js.stats_out(v) for k, v in breakdown(views, GROUPS[group_by], cfg.journal_min_sample).items()}
                  if group_by else None)
        return js.StatsResponse(
            stats=js.stats_out(compute_stats(views, cfg.journal_min_sample)), breakdown=groups, group_by=group_by,
            filters=js.FiltersOut(symbol=f.symbol, direction=f.direction, exit_reason=f.exit_reason,
                                  strategy=f.strategy, start=f.start, end=f.end, as_of=f.as_of))

    return err.guarded(run)


WEEK = Annotated[str | None, Query(pattern=r"^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$",
                                   description="Semana ISO (2026-W50); padrão: semana atual no fuso configurado")]


@router.get("/digest/weekly", response_model=js.DigestOut, responses=ERRORS,
            summary="Resumo semanal descritivo (segunda a domingo, fuso configurado)")
def weekly(week: WEEK = None, symbol: Annotated[js.Symbol | None, Query()] = None,
           db: Session = Depends(get_db), cfg: Settings = Depends(get_settings)) -> js.DigestOut:
    def run() -> js.DigestOut:
        params = DigestParams(timezone=cfg.journal_timezone, revenge_window_minutes=cfg.risk_stop_cooldown_min,
                              min_sample=cfg.journal_min_sample)
        if week is None:
            year, number = week_of(datetime.now(UTC), cfg.journal_timezone)
        else:
            year, number = int(week[:4]), int(week[6:])
        views = svc.load_views(db, symbol=symbol)
        return js.digest_out(weekly_digest(views, year, number, params))

    return err.guarded(run)


__all__ = ["JournalInputError", "router", "states"]
