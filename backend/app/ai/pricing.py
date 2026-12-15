"""Custo estimado por chamada (USD por 1 milhão de tokens; tabela pública da Anthropic, nov/2026)."""

from __future__ import annotations

PRICES_PER_MTOK: dict[str, tuple[float, float]] = {  # (entrada, saída)
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}


# Preços de outros fornecedores NÃO têm padrão: vêm da configuração (nunca chutados).
PRICES_BY_PROVIDER: dict[str, dict[str, tuple[float, float]]] = {"anthropic": PRICES_PER_MTOK}
Overrides = dict[tuple[str, str], tuple[float, float]]


def prices_for(provider: str, model: str, overrides: Overrides | None = None) -> tuple[float, float] | None:
    """(entrada, saída) US$/MTok; a configuração explícita tem precedência sobre a tabela."""
    if overrides and (provider, model) in overrides:
        return overrides[(provider, model)]
    return PRICES_BY_PROVIDER.get(provider, {}).get(model)


def estimate_cost_usd(
    model: str, input_tokens: int, output_tokens: int, prices: tuple[float, float] | None = None,
) -> float | None:
    """None quando o modelo não consta na tabela (custo desconhecido, nunca chutado)."""
    price = prices or PRICES_PER_MTOK.get(model)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)
