"""Conversões numéricas do Diário (Decimal; nunca float no cálculo)."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Any

CENT = Decimal("0.01")


def to_decimal(v: Any) -> Decimal | None:
    """Decimal finito ou None (ausente, bool, texto não numérico, NaN, infinito)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        d = v if isinstance(v, Decimal) else Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def money(v: Decimal) -> Decimal:
    """Centavos, arredondamento bancário (determinístico)."""
    return v.quantize(CENT, ROUND_HALF_EVEN)
