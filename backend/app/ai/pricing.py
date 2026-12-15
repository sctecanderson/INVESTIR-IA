"""Custo estimado por chamada (USD por 1 milhão de tokens; tabela pública da Anthropic, nov/2026)."""

from __future__ import annotations

PRICES_PER_MTOK: dict[str, tuple[float, float]] = {  # (entrada, saída)
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """None quando o modelo não consta na tabela (custo desconhecido, nunca chutado)."""
    price = PRICES_PER_MTOK.get(model)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)
