"""Guarda de política sobre a SAÍDA do modelo: barra probabilidade de lucro, ordens e promessas."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.ai.schemas import AnalysisInput, SignalExplanation

_PROB = re.compile(
    r"(probabilidade|chances?|odds)\b[^.\n]{0,50}\b(lucro|ganho|acerto|sucesso|êxito|vitória)"
    r"|\b\d{1,3}(?:[.,]\d+)?\s?%[^.\n]{0,40}\b(de\s+)?(chance|probabilidade|acerto|sucesso|lucro)"
    r"|\b(score|pontuação|nota)\b[^.\n]{0,60}\b(probabilidade|chance|taxa de acerto|% de)"
    r"|\bgarant\w+|\bcerteza de (lucro|ganho)|\bsem risco\b",
    re.IGNORECASE,
)
_ORDER = re.compile(
    r"\b(compre|execute|envie|dispare)\b|\b(compre|venda|entre)\s+agora\b|\babra\s+(uma\s+)?posi[cç][aã]o\b"
    r"|\benvie\s+(a\s+)?ordem\b",
    re.IGNORECASE,
)
_NUM = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")


@dataclass
class Verdict:
    ok: bool
    violations: list[str] = field(default_factory=list)  # bloqueiam a exibição
    warnings: list[str] = field(default_factory=list)  # informativos


def _texts(e: SignalExplanation) -> list[str]:
    out = [e.summary, e.context, e.trend]
    for lst in (e.why_generated, e.supporting_factors, e.indicators, e.risks, e.invalidation, e.facts,
                e.interpretations, e.missing_information):
        out.extend(lst)
    return out


def _parse_number(tok: str) -> float | None:
    try:
        if "," in tok:
            return float(tok.replace(".", "").replace(",", "."))
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", tok):
            return float(tok.replace(".", ""))
        return float(tok)
    except ValueError:
        return None


def _numbers_in(obj: Any) -> list[float]:
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _numbers_in(v)]
    if isinstance(obj, (list, tuple)):
        return [n for v in obj for n in _numbers_in(v)]
    if isinstance(obj, str):
        return [n for t in _NUM.findall(obj) if (n := _parse_number(t)) is not None]
    return []


def check_explanation(e: SignalExplanation, inp: AnalysisInput) -> Verdict:
    v = Verdict(ok=True)
    for t in _texts(e):
        if _PROB.search(t):
            v.violations.append("PROBABILIDADE_OU_GARANTIA")
            break
    for t in _texts(e):
        if _ORDER.search(t):
            v.violations.append("RECOMENDACAO_OU_ORDEM")
            break
    allowed = _numbers_in(inp.model_dump(mode="json"))
    for t in [*e.facts, *e.indicators]:
        for tok in _NUM.findall(t):
            x = _parse_number(tok)
            if x is None or (x < 100 and "," not in tok and "." not in tok):
                continue
            decimals = len(re.split(r"[.,]", tok)[-1]) if re.search(r"[.,]\d{1,2}$", tok) else 0
            tol = 0.5 * 10**-decimals + 1e-9
            if not any(abs(a - x) <= tol for a in allowed):
                v.warnings.append(f"NUMERO_FORA_DOS_DADOS:{tok}")
    v.ok = not v.violations
    return v
