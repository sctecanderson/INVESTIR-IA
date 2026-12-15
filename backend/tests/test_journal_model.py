"""Diário 8.2 (commit 1): projeção por eventos (append-only), regras de abertura, encerramento, cancelamento, correção."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.journal import Event, JournalCosts, JournalInputError, TradeHeader, TransitionError, project
from tests.journal_helpers import BASE, WDO, WIN, at, closed, header, opened, reg, trade

H = header()


# ---------- fluxo normal ----------
def test_registered_trade_is_planned() -> None:
    v = project(H, [reg()])
    assert v.state == "PLANEJADA" and v.result is None and not v.in_pnl and v.entry_price is None


def test_open_then_close_computes_result() -> None:
    v = trade(entry=128000, exit_=128100, reason="ALVO", contracts=2)
    assert v.state == "ENCERRADA" and v.in_pnl and v.entry_price == D(128000) and v.exit_price == D(128100)
    assert v.result is not None and v.result.net == D("40.00") and v.exit_reason == "ALVO"
    assert v.exit_at is not None and v.entry_at is not None and v.exit_at > v.entry_at


def test_open_state_has_no_result() -> None:
    v = project(H, [reg(), opened(128000, at(0))])
    assert v.state == "ABERTA" and v.result is None and not v.in_pnl and v.entry_price == D(128000)


def test_short_trade_flow() -> None:
    v = trade(pid="DIA-WDO-00001", symbol="WDO", direction="VENDA", entry=5000, exit_=4990, reason="ALVO")
    assert v.result is not None and v.result.net == D("100.00")


def test_costs_snapshot_in_header_drives_result() -> None:
    v = trade(contracts=2, costs=JournalCosts(D("0.5"), D(5), D(1)))
    assert v.result is not None and v.result.net == D("32.00")


# ---------- cancelamento × anulação ----------
def test_cancel_planned_is_cancelada_and_not_in_pnl() -> None:
    v = project(H, [reg(), Event("CANCELADA", at(1), reason="não entrei", id=2)])
    assert v.state == "CANCELADA" and not v.in_pnl and v.close_reason == "não entrei" and v.result is None


def test_cancel_open_is_anulada_with_mandatory_reason_and_excluded_from_pnl() -> None:
    v = project(H, [reg(), opened(128000, at(0)), Event("CANCELADA", at(2), reason="lançamento duplicado", id=3)])
    assert v.state == "ANULADA" and not v.in_pnl and v.result is None and v.close_reason == "lançamento duplicado"


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_cancel_requires_reason_in_both_cases(reason: str | None) -> None:
    with pytest.raises(JournalInputError):
        project(H, [reg(), Event("CANCELADA", at(1), reason=reason, id=2)])
    with pytest.raises(JournalInputError):
        project(H, [reg(), opened(128000, at(0)), Event("CANCELADA", at(2), reason=reason, id=3)])


def test_cannot_cancel_a_closed_trade() -> None:
    with pytest.raises(TransitionError):
        project(H, [reg(), opened(128000, at(0)), closed(128100, at(5)), Event("CANCELADA", at(6), reason="x", id=4)])


def test_terminal_states_are_final() -> None:
    base = [reg(), opened(128000, at(0)), closed(128100, at(5))]
    for extra in (opened(1, at(6), 4), closed(1, at(6), id=4), reg(at(6))):
        with pytest.raises(TransitionError):
            project(H, base + [extra])


# ---------- regras de transição e de horário ----------
def test_close_requires_open_and_open_cannot_repeat() -> None:
    with pytest.raises(TransitionError):
        project(H, [reg(), closed(128100, at(5), id=2)])
    with pytest.raises(TransitionError):
        project(H, [reg(), opened(128000, at(0)), opened(128010, at(1), 3)])


def test_first_event_must_be_registration() -> None:
    with pytest.raises(TransitionError):
        project(H, [opened(128000, at(0), 1)])
    with pytest.raises(TransitionError):
        project(H, [])


def test_time_rules() -> None:
    with pytest.raises(JournalInputError, match="anterior"):
        project(H, [reg(at(10)), opened(128000, at(5))])  # entrada antes do registro
    with pytest.raises(JournalInputError, match="anterior"):
        project(H, [reg(), opened(128000, at(10)), closed(128100, at(5))])  # saída antes da entrada
    project(H, [reg(), opened(128000, at(10)), closed(128100, at(10))])  # mesmo instante é aceito (fronteira)
    with pytest.raises(JournalInputError, match="fuso"):
        project(H, [reg(), Event("ABERTA", BASE.replace(tzinfo=None), {"entry_price": D(1)}, id=2)])


def test_future_events_rejected_when_now_given() -> None:
    evs = [reg(), opened(128000, at(0)), closed(128100, at(10))]
    project(H, evs, now=at(10))  # exatamente agora: aceito
    with pytest.raises(JournalInputError, match="futuro"):
        project(H, evs, now=at(9, BASE))
    with pytest.raises(JournalInputError, match="fuso"):
        project(H, evs, now=BASE.replace(tzinfo=None))


@pytest.mark.parametrize("payload", [{}, {"entry_price": 0}, {"entry_price": -5}, {"entry_price": "x"},
                                     {"entry_price": float("nan")}, {"entry_price": None}, {"entry_price": True}])
def test_invalid_entry_price(payload: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(JournalInputError):
        project(H, [reg(), Event("ABERTA", at(0), payload, id=2)])


@pytest.mark.parametrize("payload", [
    {}, {"exit_price": 128100}, {"exit_reason": "MANUAL"}, {"exit_price": 0, "exit_reason": "MANUAL"},
    {"exit_price": 128100, "exit_reason": "OUTRO"}, {"exit_price": 128100, "exit_reason": "stop"},
    {"exit_price": float("inf"), "exit_reason": "ALVO"},
])
def test_invalid_close_payload(payload: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(JournalInputError):
        project(H, [reg(), opened(128000, at(0)), Event("ENCERRADA", at(5), payload, id=3)])


def test_unknown_event_type_rejected() -> None:
    with pytest.raises(JournalInputError):
        project(H, [reg(), Event("EXCLUIDA", at(1), id=2)])


# ---------- correção (append-only) ----------
def test_correction_of_entry_while_open_keeps_original_in_trail() -> None:
    evs = [reg(), opened(128000, at(0)), Event("CORRIGIDA", at(1), {"entry_price": D(128010)}, id=3, corrects=2,
                                              reason="digitei errado")]
    v = project(H, evs)
    assert v.entry_price == D(128010) and v.corrections == 1 and v.state == "ABERTA"
    assert v.events[1].payload["entry_price"] == D(128000)  # o original continua na trilha


def test_correction_after_close_recomputes_result() -> None:
    evs = [reg(), opened(128000, at(0)), closed(128100, at(5)),
           Event("CORRIGIDA", at(6), {"exit_price": D(128050), "exit_reason": "ALVO"}, id=4, corrects=3, reason="preço certo")]
    v = project(H, evs)
    assert v.state == "ENCERRADA" and v.exit_price == D(128050) and v.exit_reason == "ALVO"
    assert v.result is not None and v.result.net == D("10.00") and v.corrections == 1


def test_entry_correction_after_close_also_recomputes() -> None:
    evs = [reg(), opened(128000, at(0)), closed(128100, at(5)),
           Event("CORRIGIDA", at(6), {"entry_price": D(128050)}, id=4, corrects=2, reason="entrada real")]
    v = project(H, evs)
    assert v.result is not None and v.result.net == D("10.00")


def test_last_correction_wins() -> None:
    evs = [reg(), opened(128000, at(0)),
           Event("CORRIGIDA", at(1), {"entry_price": D(128010)}, id=3, corrects=2, reason="a"),
           Event("CORRIGIDA", at(2), {"entry_price": D(128020)}, id=4, corrects=2, reason="b")]
    v = project(H, evs)
    assert v.entry_price == D(128020) and v.corrections == 2


@pytest.mark.parametrize("ev", [
    Event("CORRIGIDA", at(6), {"entry_price": D(1)}, id=4, corrects=2, reason=None),  # sem motivo
    Event("CORRIGIDA", at(6), {"entry_price": D(1)}, id=4, corrects=2, reason="  "),
    Event("CORRIGIDA", at(6), {"entry_price": D(1)}, id=4, corrects=None, reason="x"),  # sem alvo
    Event("CORRIGIDA", at(6), {"entry_price": D(1)}, id=4, corrects=99, reason="x"),  # alvo inexistente
    Event("CORRIGIDA", at(6), {"entry_price": D(1)}, id=4, corrects=1, reason="x"),  # alvo é REGISTRADA
    Event("CORRIGIDA", at(6), {"exit_price": D(1)}, id=4, corrects=2, reason="x"),  # campo de saída em evento de entrada
    Event("CORRIGIDA", at(6), {"entry_price": D(1)}, id=4, corrects=3, reason="x"),  # campo de entrada em evento de saída
    Event("CORRIGIDA", at(6), {}, id=4, corrects=2, reason="x"),  # nada a corrigir
    Event("CORRIGIDA", at(6), {"entry_price": D(1), "stop": D(2)}, id=4, corrects=2, reason="x"),  # campo não corrigível
    Event("CORRIGIDA", at(6), {"entry_price": D(-1)}, id=4, corrects=2, reason="x"),  # preço inválido
])
def test_invalid_corrections(ev: Event) -> None:
    with pytest.raises((JournalInputError, TransitionError)):
        project(H, [reg(), opened(128000, at(0)), closed(128100, at(5)), ev])


def test_correction_rejected_in_planned_cancelled_annulled() -> None:
    corr = Event("CORRIGIDA", at(9), {"entry_price": D(1)}, id=9, corrects=2, reason="x")
    for evs in ([reg()],
                [reg(), Event("CANCELADA", at(1), reason="x", id=2)],
                [reg(), opened(128000, at(0)), Event("CANCELADA", at(2), reason="x", id=3)]):
        with pytest.raises(TransitionError):
            project(H, evs + [corr])


def test_bad_exit_reason_correction() -> None:
    evs = [reg(), opened(128000, at(0)), closed(128100, at(5))]
    with pytest.raises(JournalInputError):
        project(H, evs + [Event("CORRIGIDA", at(6), {"exit_reason": "XYZ"}, id=4, corrects=3, reason="x")])
    ok = project(H, evs + [Event("CORRIGIDA", at(6), {"exit_reason": "STOP"}, id=4, corrects=3, reason="x")])
    assert ok.exit_reason == "STOP"


# ---------- notas ----------
def test_notes_do_not_change_state_and_work_in_every_state() -> None:
    n = lambda t, i: Event("NOTA", at(t), {"text": "contexto"}, id=i)
    assert project(H, [reg(), n(1, 2)]).notes == ("contexto",)
    assert project(H, [reg(), opened(128000, at(0)), n(1, 3)]).state == "ABERTA"
    assert project(H, [reg(), Event("CANCELADA", at(1), reason="x", id=2), n(2, 3)]).state == "CANCELADA"
    v = project(H, [reg(), opened(128000, at(0)), closed(128100, at(5)), n(6, 4)])
    assert v.state == "ENCERRADA" and v.notes == ("contexto",)


@pytest.mark.parametrize("text", ["", "   ", "x" * 501, None])
def test_invalid_notes(text: str | None) -> None:
    with pytest.raises(JournalInputError):
        project(H, [reg(), Event("NOTA", at(1), {"text": text}, id=2)])


def test_note_before_registration_time_rejected() -> None:
    with pytest.raises(JournalInputError):
        project(H, [reg(at(10)), Event("NOTA", at(5), {"text": "x"}, id=2)])


# ---------- avisos (não bloqueiam) ----------
def test_warnings_are_non_blocking() -> None:
    assert "STOP_COM_RESULTADO_POSITIVO" in trade(entry=128000, exit_=128100, reason="STOP").warnings
    assert "ALVO_COM_RESULTADO_NEGATIVO" in trade(entry=128000, exit_=127900, reason="ALVO").warnings
    assert trade(entry=128000, exit_=127900, reason="STOP").warnings == ()
    assert trade(entry=128000, exit_=128100, reason="ALVO").warnings == ()
    v = project(header(diverges_from_signal=True, signal_id="SIM-WIN-00001"), [reg()])
    assert v.warnings == ("DIVERGE_DO_SINAL",) and v.header.signal_id == "SIM-WIN-00001"


def test_r_multiple_available_with_planned_stop() -> None:
    v = trade(entry=128000, exit_=128100, stop=D(127950))
    assert v.result is not None and v.result.r_multiple == D("2.00")


# ---------- cabeçalho imutável e validações ----------
def test_header_and_events_are_immutable() -> None:
    v = trade()
    with pytest.raises(FrozenInstanceError):
        v.state = "ABERTA"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        v.header.contracts = 9  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        v.events[0].type = "NOTA"  # type: ignore[misc]
    assert isinstance(v.events, tuple)


def test_projection_is_deterministic_and_pure() -> None:
    evs = [reg(), opened(128000, at(0)), closed(128100, at(5))]
    snapshot = list(evs)
    assert project(H, evs) == project(H, evs) and evs == snapshot


@pytest.mark.parametrize("kw", [
    {"direction": "NEUTRO"}, {"contracts": 0}, {"contracts": 1.5}, {"contracts": True}, {"public_id": ""},
    {"planned_entry": D(0)}, {"planned_stop": D(-1)},
    {"planned_entry": D(128000), "planned_stop": D(128100)},  # compra com stop acima
    {"direction": "VENDA", "planned_entry": D(128000), "planned_stop": D(127900)},  # venda com stop abaixo
    {"planned_entry": D(128000), "planned_targets": (D(127000),)},  # alvo do lado errado
    {"strategy_label": "x" * 501}, {"setup_note": "x" * 501},
])
def test_invalid_headers(kw: dict) -> None:  # type: ignore[type-arg]
    args = {"public_id": "DIA-WIN-1", "symbol": "WIN", "direction": "COMPRA", "contracts": 1, "spec": WIN,
            "costs": JournalCosts()} | kw
    with pytest.raises(JournalInputError):
        TradeHeader(**args)


def test_header_symbol_must_match_contract() -> None:
    with pytest.raises(JournalInputError):
        TradeHeader("DIA-WIN-1", "WIN", "COMPRA", 1, WDO, JournalCosts())


def test_valid_short_header_with_targets() -> None:
    h = TradeHeader("DIA-WDO-1", "WDO", "VENDA", 1, WDO, JournalCosts(), planned_entry=D(5000),
                    planned_stop=D(5010), planned_targets=(D(4990), D(4980)))
    assert project(h, [reg()]).state == "PLANEJADA"


def test_events_timestamps_keep_utc_offset_semantics() -> None:
    other = BASE.astimezone(__import__("zoneinfo").ZoneInfo("America/Sao_Paulo"))
    v = project(H, [Event("REGISTRADA", other, id=1), opened(128000, at(0) + timedelta(0), 2)])
    assert v.state == "ABERTA"
