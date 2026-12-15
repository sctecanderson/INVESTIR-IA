"""Gate de geração de sinais: sem dado íntegro, atual e rastreável, NÃO há sinal."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.domain.provenance import DataProvenance, DataQuality
from app.guards.validation import Issue

MIN_BARS_5M = 60  # histórico mínimo para indicadores confiáveis
FUTURE_TOLERANCE = timedelta(seconds=5)


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reasons: list[dict[str, str]] = field(default_factory=list)

    @property
    def codes(self) -> list[str]:
        return [r["code"] for r in self.reasons]


def evaluate_gate(
    provenance: DataProvenance | None,
    issues: list[Issue],
    bars_5m: int,
    now: datetime,
    max_age: timedelta,
) -> GateDecision:
    reasons: list[dict[str, str]] = []

    def add(code: str, msg: str) -> None:
        reasons.append({"code": code, "message": msg})

    if provenance is None or not provenance.source.strip():
        add("ORIGEM_AUSENTE", "Dados sem origem registrada")
    if provenance is not None:
        if provenance.as_of.tzinfo is None:
            add("TIMESTAMP_SEM_FUSO", "Timestamp dos dados sem fuso horário")
        else:
            if provenance.as_of - now > FUTURE_TOLERANCE:
                add("TIMESTAMP_FUTURO", "Timestamp dos dados está no futuro")
            if now - provenance.as_of > max_age:
                age = int((now - provenance.as_of).total_seconds())
                add("DADOS_DESATUALIZADOS", f"Último dado tem {age}s (limite {int(max_age.total_seconds())}s)")
        if provenance.quality is DataQuality.UNVERIFIED:
            add("QUALIDADE_NAO_VERIFICADA", "Qualidade dos dados não verificada")
    if issues:
        add("SERIE_INVALIDA", f"{len(issues)} problema(s) de integridade, ex.: {issues[0].code}")
    if bars_5m < MIN_BARS_5M:
        add("DADOS_INSUFICIENTES", f"{bars_5m} barras de 5m (mínimo {MIN_BARS_5M})")
    return GateDecision(allowed=not reasons, reasons=reasons)
