"""Validação de integridade de séries de candles (origem dos números, não só rótulos)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.quant.indicators import Candle


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    index: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {"code": self.code, "message": self.message, "index": self.index}


def validate_candles(candles: list[Candle], step_s: int = 60, tick: float | None = None) -> list[Issue]:
    """Retorna a lista de problemas encontrados (vazia = série íntegra)."""
    issues: list[Issue] = []
    prev_t: int | None = None
    for i, c in enumerate(candles):
        vals = (c["open"], c["high"], c["low"], c["close"], c["volume"])
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
            issues.append(Issue("VALOR_NAO_NUMERICO", "Valor ausente, NaN ou infinito", i))
            continue
        if min(c["open"], c["high"], c["low"], c["close"]) <= 0:
            issues.append(Issue("PRECO_NAO_POSITIVO", "Preço menor ou igual a zero", i))
        if c["high"] < max(c["open"], c["close"]) or c["low"] > min(c["open"], c["close"]):
            issues.append(Issue("OHLC_INCONSISTENTE", "Máxima/mínima incoerentes com abertura/fechamento", i))
        if c["volume"] < 0:
            issues.append(Issue("VOLUME_NEGATIVO", "Volume negativo", i))
        if tick and abs(c["close"] / tick - round(c["close"] / tick)) > 1e-6:
            issues.append(Issue("FORA_DO_TICK", "Preço fora do múltiplo do tick", i))
        if prev_t is not None:
            if c["time"] == prev_t:
                issues.append(Issue("TIMESTAMP_DUPLICADO", "Candle duplicado", i))
            elif c["time"] < prev_t:
                issues.append(Issue("TIMESTAMP_FORA_DE_ORDEM", "Candles fora de ordem", i))
            elif (c["time"] - prev_t) % step_s != 0:
                issues.append(Issue("TIMESTAMP_DESALINHADO", "Timestamp fora da grade do timeframe", i))
        prev_t = c["time"]
    return issues
