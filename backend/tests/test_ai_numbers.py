"""Normalização numérica da checagem 'número fora dos dados' (pt-BR, internacional, tolerância de arredondamento)."""

from __future__ import annotations

import pytest

from app.ai.validation import _NUM, check_explanation, interpretations, number_matches
from tests.ai_fakes import good_explanation
from tests.test_ai_validation import make_input

# valores presentes na entrada (como o motor os calculou)
DATA = [1.863, 0.617, 85.14, 128300.0, 128150.0, 128120.5, 128126.25, 37.94, 4.0, 1.45]


def flagged(*facts: str) -> list[str]:
    inp = make_input(volatility_ratio=1.863, efficiency_ratio=0.617, rsi14=85.14, last_close=128300.0,
                     ema9=128120.5, vwap=128126.25, atr14=37.94, volume_ratio=4.0)
    v = check_explanation(good_explanation(facts=list(facts)), inp)
    return [w.split(":", 1)[1] for w in v.warnings if w.startswith("NUMERO_FORA_DOS_DADOS")]


def test_real_case_from_the_live_call_is_no_longer_a_false_positive() -> None:
    # a resposta real do gpt-6-luna escreveu 1.863 e 0.617 (ponto decimal) e foi sinalizada por engano
    assert flagged("Volatility ratio: 1.863", "Efficiency ratio: 0.617") == []


@pytest.mark.parametrize("tok", [
    "1.863", "1,863",          # decimal internacional e decimal pt-BR do mesmo valor
    "0.617", "0,617",
    "85.14", "85,14",
    "128300", "128300.0", "128.300", "128,300", "128.300,0", "128,300.0",   # milhar pt-BR/intl, com e sem decimal
    "128120.5", "128.120,5", "128,120.5",                                   # decimal com milhar nos dois padrões
    "128126.25", "128.126,25", "128,126.25",
    "85.1", "85,1",            # arredondamento coerente com a casa escrita
    "128.126",                 # 128126,25 arredondado e escrito com milhar
])
def test_equivalent_representations_are_accepted(tok: str) -> None:
    assert number_matches(tok, DATA), tok
    assert _NUM.findall(tok) == [tok]  # nenhum formato é quebrado em dois números


@pytest.mark.parametrize("tok", [
    "1.864", "1,864",          # 1 milésimo de diferença
    "1863", "1.863.000",       # ordem de grandeza errada (a leitura de milhar de "1.863" NÃO vale sozinha)
    "617", "0.618",
    "85.2", "85,3",            # arredondamento incompatível
    "131.000", "131000",       # número ausente da entrada
    "87,3", "87.3",
    "128.301", "128,301",
    "128.121,5",
])
def test_absent_or_incompatible_numbers_are_rejected(tok: str) -> None:
    assert not number_matches(tok, DATA), tok


def test_ambiguous_token_is_resolved_by_the_data_not_accepted_blindly() -> None:
    assert [v for v, _ in interpretations("1.863")] == [1.863, 1863.0]  # duas leituras possíveis…
    assert number_matches("1.863", [1.863]) and number_matches("1.863", [1863.0])  # …cada uma só vale se bater com a entrada
    assert not number_matches("1.863", [18.63, 186.3, 2.0])  # nenhuma bate ⇒ rejeitado


def test_thousands_group_never_starts_with_zero() -> None:
    assert interpretations("0.617") == [(0.617, 3)]  # nunca vira 617
    assert interpretations("0,617") == [(0.617, 3)]
    assert not number_matches("0.617", [617.0])


def test_unambiguous_formats() -> None:
    assert interpretations("128.120,5") == [(128120.5, 1)]
    assert interpretations("128,120.5") == [(128120.5, 1)]
    assert interpretations("1.234.567") == [(1234567.0, 0)]
    assert interpretations("12345.678") == [(12345.678, 3)]  # 5 dígitos antes do separador: só pode ser decimal
    assert interpretations("85,14") == [(85.14, 2)]


def test_small_integers_are_not_checked_but_three_digit_numbers_are() -> None:
    assert flagged("O RSI usa período 14 e EMA 9.") == []
    assert flagged("O preço foi a 777.") == ["777"]


def test_flagged_tokens_keep_their_original_spelling() -> None:
    assert flagged("O preço tocou 131.000 e o ATR vale 87,3.") == ["131.000", "87,3"]
    assert flagged("Último preço 128.300 e VWAP 128,126.25 e RSI 85.14.") == []


def test_numbers_inside_input_text_count_as_present() -> None:
    inp = make_input()  # o texto da entrada traz "2026-12-09T12:40:00": 2026 não deve ser sinalizado
    v = check_explanation(good_explanation(facts=["Sinal emitido em 2026."]), inp)
    assert v.warnings == []
