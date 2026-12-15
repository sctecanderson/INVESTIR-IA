"""Erros do Risk Engine."""

from __future__ import annotations


class RiskConfigError(ValueError):
    """Parâmetro de configuração inválido (capital, percentuais, janelas, contrato)."""


class RiskInputError(ValueError):
    """Entrada operacional inválida (plano incoerente, operação no futuro, data sem fuso)."""
