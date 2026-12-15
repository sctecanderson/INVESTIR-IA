"""Diário 8.2 (commit 1): estados e transições (tabela completa, par a par)."""

from __future__ import annotations

import itertools

import pytest

from app.journal import TransitionError
from app.journal import states as st


def test_state_and_event_catalogs() -> None:
    assert st.STATES == ("PLANEJADA", "ABERTA", "ENCERRADA", "CANCELADA", "ANULADA")
    assert st.TERMINAL == {"ENCERRADA", "CANCELADA", "ANULADA"}
    assert st.EXIT_REASONS == ("ALVO", "STOP", "MANUAL", "EXPIRACAO")


@pytest.mark.parametrize(("state", "event", "expected"), [
    (None, "REGISTRADA", "PLANEJADA"),
    ("PLANEJADA", "ABERTA", "ABERTA"),
    ("PLANEJADA", "CANCELADA", "CANCELADA"),  # "não entrei"
    ("ABERTA", "ENCERRADA", "ENCERRADA"),
    ("ABERTA", "CANCELADA", "ANULADA"),  # lançamento indevido, classificado à parte
])
def test_every_legal_transition(state: str | None, event: str, expected: str) -> None:
    assert st.next_state(state, event) == expected


def test_every_other_combination_is_forbidden() -> None:
    legal = set(st.TRANSITIONS)
    for state, event in itertools.product([None, *st.STATES], st.STATE_EVENTS):
        if (state, event) in legal:
            continue
        with pytest.raises(TransitionError):
            st.next_state(state, event)


def test_terminal_states_have_no_exit() -> None:
    for terminal in st.TERMINAL:
        assert not any(s == terminal for s, _ in st.TRANSITIONS)


def test_no_close_without_open_and_no_double_open() -> None:
    for state, event in (("PLANEJADA", "ENCERRADA"), ("ABERTA", "ABERTA"), ("ENCERRADA", "ABERTA"),
                         ("CANCELADA", "ABERTA"), ("ANULADA", "ENCERRADA"), ("ENCERRADA", "CANCELADA"),
                         ("ENCERRADA", "ENCERRADA"), ("ABERTA", "REGISTRADA")):
        with pytest.raises(TransitionError):
            st.next_state(state, event)


def test_allowed_events_per_state() -> None:
    assert set(st.allowed_events("PLANEJADA")) == {"ABERTA", "CANCELADA", "NOTA"}
    assert set(st.allowed_events("ABERTA")) == {"ENCERRADA", "CANCELADA", "NOTA", "CORRIGIDA"}
    assert set(st.allowed_events("ENCERRADA")) == {"NOTA", "CORRIGIDA"}
    assert set(st.allowed_events("CANCELADA")) == {"NOTA"}
    assert set(st.allowed_events("ANULADA")) == {"NOTA"}
