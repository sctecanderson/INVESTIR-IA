"""Erros do Diário de Operações."""

from __future__ import annotations


class JournalInputError(ValueError):
    """Entrada inválida (preço, horário, texto, campo obrigatório ausente)."""


class TransitionError(JournalInputError):
    """Evento não permitido no estado atual da operação."""
