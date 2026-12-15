"""Estados e transições de uma operação do Diário (a tabela abaixo é a única fonte da verdade)."""

from __future__ import annotations

from typing import Final

from app.journal.errors import TransitionError

# estados
PLANEJADA: Final = "PLANEJADA"  # registrada, ainda sem entrada
ABERTA: Final = "ABERTA"  # entrada informada
ENCERRADA: Final = "ENCERRADA"  # saída informada (terminal; entra no P&L)
CANCELADA: Final = "CANCELADA"  # "não entrei" (terminal; sem P&L)
ANULADA: Final = "ANULADA"  # lançamento indevido de operação ABERTA (terminal; fora do P&L, contada à parte)
STATES: Final = (PLANEJADA, ABERTA, ENCERRADA, CANCELADA, ANULADA)
TERMINAL: Final = frozenset({ENCERRADA, CANCELADA, ANULADA})

# eventos (append-only)
REGISTRADA: Final = "REGISTRADA"
EV_ABERTA: Final = "ABERTA"
EV_ENCERRADA: Final = "ENCERRADA"
EV_CANCELADA: Final = "CANCELADA"
CORRIGIDA: Final = "CORRIGIDA"  # não muda o estado
NOTA: Final = "NOTA"  # não muda o estado
EVENT_TYPES: Final = (REGISTRADA, EV_ABERTA, EV_ENCERRADA, EV_CANCELADA, CORRIGIDA, NOTA)

EXIT_REASONS: Final = ("ALVO", "STOP", "MANUAL", "EXPIRACAO")

# (estado atual, evento de estado) -> novo estado. Fora daqui, a transição é proibida.
TRANSITIONS: Final[dict[tuple[str | None, str], str]] = {
    (None, REGISTRADA): PLANEJADA,
    (PLANEJADA, EV_ABERTA): ABERTA,
    (PLANEJADA, EV_CANCELADA): CANCELADA,
    (ABERTA, EV_ENCERRADA): ENCERRADA,
    (ABERTA, EV_CANCELADA): ANULADA,  # cancelar operação aberta = lançamento indevido
}
STATE_EVENTS: Final = frozenset(e for _, e in TRANSITIONS)
# eventos que não mudam o estado e em quais estados são aceitos
ANNOTATION_STATES: Final[dict[str, frozenset[str]]] = {
    NOTA: frozenset(STATES),
    CORRIGIDA: frozenset({ABERTA, ENCERRADA}),
}


def next_state(state: str | None, event: str) -> str:
    """Novo estado para um evento de estado; TransitionError se não permitido."""
    try:
        return TRANSITIONS[(state, event)]
    except KeyError:
        raise TransitionError(f"transição proibida: {event} em {state or 'operação inexistente'}") from None


def allowed_events(state: str) -> tuple[str, ...]:
    """Eventos aceitos no estado (para a API/auditoria)."""
    out = [e for (s, e) in TRANSITIONS if s == state]
    out += [e for e, sts in ANNOTATION_STATES.items() if state in sts]
    return tuple(out)
