"""Saneamento do texto de uma resposta rejeitada antes de guardá-la para diagnóstico."""

from __future__ import annotations

import re
from typing import Any

MAX_STR = 2000
MAX_ITEMS = 20
_SECRETS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),  # chaves no estilo OpenAI/Anthropic
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|senha|password|authorization)\b\s*[:=]\s*\S+"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*"),  # JWT
)


def scrub(text: str) -> str:
    for rx in _SECRETS:
        text = rx.sub("[REDIGIDO]", text)
    return text[:MAX_STR]


def redact(obj: Any) -> Any:
    """Copia limitada (tamanho e nº de itens) e sem padrões de credencial."""
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, dict):
        return {str(k)[:60]: redact(v) for k, v in list(obj.items())[:MAX_ITEMS * 2]}
    if isinstance(obj, (list, tuple)):
        return [redact(v) for v in obj[:MAX_ITEMS]]
    return obj if isinstance(obj, (int, float, bool)) or obj is None else scrub(str(obj))
