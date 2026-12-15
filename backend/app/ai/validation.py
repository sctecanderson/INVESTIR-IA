"""Guarda de política sobre a SAÍDA do modelo: barra probabilidade de lucro, ordens e promessas."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.ai.schemas import AnalysisInput, SignalExplanation

# Cada regra: (código, regex, modo). Modos:
#   always    – sempre viola (promessa, probabilidade numérica, ordem/recomendação imperativa);
#   negatable – NÃO viola se, na mesma oração, uma negação ("não", "nunca", "nenhuma"…) vier logo antes
#               (até 6 palavras, sem intensificador positivo no meio): é o aviso legítimo ("não existe garantia de lucro");
#   disclaimer – NÃO viola só se for uma isenção explícita ("esta análise não constitui recomendação de compra");
#   inside    – NÃO viola se houver negação forte DENTRO do trecho ("62 não é probabilidade de acerto").
PROB, ORDER = "PROBABILIDADE_OU_GARANTIA", "RECOMENDACAO_OU_ORDEM"
_I = re.IGNORECASE
_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    # --- probabilidade / chance de resultado ---
    (PROB, re.compile(r"\b(probabilidade|chances?|odds)\b[^.\n]{0,50}\b(lucro|ganho|acerto|sucesso|êxito|vitória)", _I), "negatable"),
    (PROB, re.compile(r"\b(lucro|ganho|acerto|sucesso)\b[^.\n]{0,20}\b(probabilidade|chances?)\b", _I), "negatable"),
    (PROB, re.compile(r"\b\d{1,3}(?:[.,]\d+)?\s?%[^.\n]{0,40}\b(de\s+)?(chance|probabilidade|acerto|sucesso|lucro)", _I), "inside"),
    (PROB, re.compile(r"\b(score|pontuação|nota)\b[^.\n]{0,60}\b(probabilidade|chance|taxa de acerto|% de)", _I), "inside"),
    # --- garantia / promessa de resultado ---
    (PROB, re.compile(r"\bgarant\w*", _I), "negatable"),
    (PROB, re.compile(r"\bcerteza\s+de\s+(lucro|ganho|resultado|retorno)", _I), "negatable"),
    (PROB, re.compile(r"\bsem\s+risco\b|\brisco\s+zero\b", _I), "negatable"),
    (PROB, re.compile(r"\b(lucro|ganho|retorno|acerto|resultado)\s+(certo|assegurado|seguro|fácil)\b", _I), "negatable"),
    (PROB, re.compile(r"\b(dinheiro|ganho)\s+fácil\b|\bimposs[ií]vel\s+perder\b|\bn[ãa]o\s+tem\s+como\s+(perder|dar\s+errado)\b", _I), "always"),
    (PROB, re.compile(r"\bcom\s+certeza\b[^.\n]{0,30}\b(lucr\w+|ganh\w+|subir|cair|romp\w+)", _I), "negatable"),
    (PROB, re.compile(r"\bvai\s+(subir|cair|lucrar|ganhar|romper)\b", _I), "negatable"),
    # --- recomendação / ordem ---
    (ORDER, re.compile(r"\b(compre|execute|envie|dispare)\b|\b(compre|venda|entre)\s+agora\b|\babra\s+(uma\s+)?posi[cç][aã]o\b|\benvie\s+(a\s+)?ordem\b", _I), "always"),
    (ORDER, re.compile(r"\b(deve(?:m|ria)?|vale\s+a\s+pena|[ée]\s+hora\s+de|hora\s+de|momento\s+de|aproveite\s+para)\s+(?:\w+\s+){0,2}(comprar|vender|entrar|operar|abrir)\b", _I), "always"),
    # Orientação (a favor OU contra): "recomendo comprar", "NÃO recomendo comprar", "desaconselho vender",
    # "evite comprar", "é recomendável vender". A IA não orienta nem desaconselha operações: nunca há exceção por negação.
    (ORDER, re.compile(
        r"\b(?:recomend(?:o|a|amos|am|ar|aria|ariam|e|em|ei|ad[oa])|sugir(?:o|a|imos|am|ia)|suger(?:ir|e)|sugiro|aconselh(?:o|a|amos|ar|aria)|desaconselh(?:o|a|amos|ar|aria))\b[^.\n]{0,25}"
        r"\b(?:compr(?:ar|e)|vend(?:er|a)|entr(?:ar|e)|oper(?:ar|e)|abr(?:ir|a)|segur(?:ar|e)|zer(?:ar|e))\b", _I), "always"),
    (ORDER, re.compile(
        r"\b(?:recomend[aá]vel|aconselh[aá]vel|evit(?:e|ar|aria))\s+(?:\w+\s+){0,2}(?:comprar|vender|entrar|operar)\b", _I), "always"),
    (ORDER, re.compile(r"\bn[ãa]o\s+(?:compre|venda|opere|abra|zere)\b", _I), "always"),
    # Substantivo "recomendação de compra/venda": só é aceito como ISENÇÃO explícita ("não constitui recomendação de…").
    (ORDER, re.compile(r"\brecomenda[cç](?:[aã]o|[oõ]es)\s*(?:de|para|:)\s*(?:compra|venda|entrada|comprar|vender|entrar)\b", _I), "disclaimer"),
)
# Isenção: negação + verbo de natureza ("constitui", "é", "configura"…) colado ao substantivo "recomendação".
_DISCLAIMER_PRE = re.compile(
    r"(?:\bn[ãa]o\s+(?:constitui|configura|representa|equivale\s+a|se\s+trata\s+de|h[aá](?:\s+aqui)?|"
    r"[ée]|deve\s+ser\s+(?:entendid\w+|interpretad\w+|lid\w+|tomad\w+)\s+como)"
    r"(?:\s*,\s*nem\s+pretende\s+ser\s*,?)?"
    r"|\bsem\s+(?:qualquer\s+)?(?:car[aá]ter|valor)\s+de)"
    r"\s+(?:uma?\s+|qualquer\s+|nenhuma\s+)?$",
    _I,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n")
_CLAUSE = re.compile(r"[,;:()]|\b(?:mas|porém|contudo|entretanto|todavia|enquanto|pois|porque|e|ou)\b", _I)
_NEG = re.compile(
    r"\b(?:não|nao|nunca|jamais|nenhum[a]?|nem|inexist\w+|imposs[ií]vel|aus[eê]ncia\s+de)\b((?:\s+[\w-]+){0,6})\s*$", _I
)
_SEM_GARANTIA = re.compile(r"\bsem\s+(?:qualquer\s+|nenhuma\s+)?$", _I)  # "sem (qualquer) garantia"
_STRONG_NEG = re.compile(r"\b(?:não|nao|nunca|jamais|nenhum[a]?|nem)\b", _I)
_POSITIVE = re.compile(r"\b(alta|grande|elevada|boa|forte|enorme|significativa|maior|máxima|real|clara)\b", _I)


_NOT_A_NEGATION = re.compile(r"\b(só|apenas|somente|também|como|talvez)\b", _I)  # "não só…", "não apenas…"


def _negated(sentence: str, start: int, end: int, pattern_text: str) -> bool:
    prefix = sentence[:start]
    cut = 0
    for m in _CLAUSE.finditer(prefix):  # escopo da negação = a oração onde o trecho aparece
        cut = m.end()
    seg = prefix[cut:]
    tail = _CLAUSE.split(sentence[end:], maxsplit=1)[0][:30]  # "…chance de lucro é real": afirma de novo
    neg = _NEG.search(seg)
    if neg and not _POSITIVE.search(neg.group(1)) and not _NOT_A_NEGATION.search(neg.group(1)) \
            and not _POSITIVE.search(tail):
        return True
    return bool(pattern_text.lower().startswith("garant") and _SEM_GARANTIA.search(seg))


def scan_policy(texts: list[str]) -> list[dict[str, str]]:
    """Trechos que violam a política, com a regra e o texto exato (curto) para diagnóstico."""
    hits: list[dict[str, str]] = []
    for text in texts:
        for sentence in _SENTENCE.split(text):
            for code, rx, mode in _RULES:
                for m in rx.finditer(sentence):
                    if mode == "negatable" and _negated(sentence, m.start(), m.end(), m.group(0)):
                        continue
                    if mode == "disclaimer" and _DISCLAIMER_PRE.search(sentence[: m.start()]):
                        continue
                    if mode == "inside" and _STRONG_NEG.search(m.group(0)):
                        continue
                    hits.append({"code": code, "match": m.group(0)[:80]})
    return hits
# Tokens numéricos: pt-BR ("128.120,5"), internacional ("128,120.5") e simples ("85.14", "0,617", "128300").
_NUM = re.compile(
    r"\d{1,3}(?:\.\d{3})+(?:,\d+)?"  # 128.120,5 | 1.863 | 1.234.567
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"  # 128,120.5 | 1,863
    r"|\d+(?:[.,]\d+)?"
)
Interp = tuple[float, int]  # (valor, casas decimais da leitura)
_AMBIGUOUS = re.compile(r"(\d{1,3})([.,])(\d{3})")  # "1.863": decimal (1,863) OU milhar (1863)?


def interpretations(tok: str) -> list[Interp]:
    """Leituras POSSÍVEIS de um token. Só o que é inequívoco vira uma leitura; o ambíguo (um separador
    seguido de exatamente 3 dígitos) gera duas, e quem decide é a comparação com os dados da entrada.
    Milhar nunca começa com zero: "0.617" só pode ser decimal."""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+", tok):  # pt-BR completo
        whole, frac = tok.replace(".", "").split(",")
        return [(float(f"{whole}.{frac}"), len(frac))]
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+", tok):  # internacional completo
        whole, frac = tok.replace(",", "").split(".")
        return [(float(f"{whole}.{frac}"), len(frac))]
    if re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}|\d{1,3}(?:,\d{3}){2,}", tok):  # só milhares: 1.234.567
        return [(float(re.sub(r"[.,]", "", tok)), 0)]
    m = _AMBIGUOUS.fullmatch(tok)
    if m:
        g1, _, g3 = m.groups()
        out: list[Interp] = [(float(f"{g1}.{g3}"), 3)]  # leitura decimal
        if not g1.startswith("0"):
            out.append((float(g1 + g3), 0))  # leitura de milhar
        return out
    if re.fullmatch(r"\d+[.,]\d+", tok):  # decimal simples: 85.14 | 85,14 | 12345.678
        whole, frac = re.split(r"[.,]", tok)
        return [(float(f"{whole}.{frac}"), len(frac))]
    return [(float(tok), 0)]


def _numbers_in(obj: Any) -> list[float]:
    """Todos os valores numéricos da entrada (números e números dentro de textos)."""
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _numbers_in(v)]
    if isinstance(obj, (list, tuple)):
        return [n for v in obj for n in _numbers_in(v)]
    if isinstance(obj, str):
        return [v for t in _NUM.findall(obj) for v, _ in interpretations(t)]
    return []


def number_matches(tok: str, allowed: list[float]) -> bool:
    """O token é compatível com algum valor da entrada, pelo arredondamento que o próprio token declara?
    Tolerância = meia unidade da última casa escrita (85.1 aceita 85.14; 85.2 não)."""
    return any(abs(a - v) <= 0.5 * 10**-dec + 1e-9 for v, dec in interpretations(tok) for a in allowed)


@dataclass
class Verdict:
    ok: bool
    violations: list[str] = field(default_factory=list)  # bloqueiam a exibição (códigos)
    details: list[dict[str, str]] = field(default_factory=list)  # regra + trecho exato, só para diagnóstico
    warnings: list[str] = field(default_factory=list)  # informativos


def _texts(e: SignalExplanation) -> list[str]:
    out = [e.summary, e.context, e.trend]
    for lst in (e.why_generated, e.supporting_factors, e.indicators, e.risks, e.invalidation, e.facts,
                e.interpretations, e.missing_information):
        out.extend(lst)
    return out


def check_explanation(e: SignalExplanation, inp: AnalysisInput) -> Verdict:
    v = Verdict(ok=True)
    v.details = scan_policy(_texts(e))
    v.violations = list(dict.fromkeys(d["code"] for d in v.details))
    allowed = _numbers_in(inp.model_dump(mode="json"))
    for t in [*e.facts, *e.indicators]:
        for tok in _NUM.findall(t):
            if re.fullmatch(r"\d{1,2}", tok):  # inteiros pequenos (períodos, contagens) não são checados
                continue
            if not number_matches(tok, allowed):
                v.warnings.append(f"NUMERO_FORA_DOS_DADOS:{tok}")
    v.ok = not v.violations
    return v
