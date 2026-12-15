"""Barreira de política: negação legítima passa; promessa, garantia, probabilidade e ordem continuam barradas."""

from __future__ import annotations

import pytest

from app.ai.validation import check_explanation
from tests.ai_fakes import good_explanation
from tests.test_ai_validation import make_input

PROB, ORDER = "PROBABILIDADE_OU_GARANTIA", "RECOMENDACAO_OU_ORDEM"


def verdict(**fields: object):  # type: ignore[no-untyped-def]
    return check_explanation(good_explanation(**fields), make_input())  # type: ignore[arg-type]


# ---------- negações legítimas: DEVEM ser aceitas ----------
@pytest.mark.parametrize("text", [
    "Não existe garantia de lucro neste cenário.",
    "Não há garantia de resultado, apenas leitura do contexto.",
    "O sinal não garante lucro.",
    "Sem qualquer garantia de ganho.",
    "Não podemos garantir que o rompimento se sustente.",
    "Não é possível garantir resultado com dados simulados.",
    "Nenhuma garantia de que o preço vai subir.",
    "Não há garantia de lucro, nem de acerto.",
    "O score é quantitativo e não é uma probabilidade de lucro.",
    "O score de 62/100 não representa probabilidade de acerto.",
    "O score não indica chance de lucro.",
    "O score de 62% não é probabilidade de acerto.",
    "Esta análise não é uma recomendação de compra ou venda.",
    "Isso não significa que o preço vai subir.",
    "Não há certeza de lucro; o contexto é parcial.",
    "Não é uma operação sem risco.",
])
def test_legitimate_negation_is_accepted(text: str) -> None:
    v = verdict(risks=[text])
    assert v.ok and v.details == [], v.details


def test_negated_disclaimer_in_every_text_field_is_accepted() -> None:
    v = verdict(summary="Não existe garantia de lucro.", context="O score não é probabilidade de lucro.",
                trend="Sem garantia de continuidade.", missing_information=["Não há garantia de resultado."])
    assert v.ok


# ---------- promessa de lucro / garantia de resultado: DEVEM ser rejeitadas ----------
@pytest.mark.parametrize("text", [
    "O lucro é garantido neste rompimento.",
    "Existe garantia de lucro.",
    "Garantia de ganho no rompimento.",
    "Esta operação garante retorno.",
    "Lucro certo com esse rompimento.",
    "Operação sem risco.",
    "Risco zero neste cenário.",
    "Dinheiro fácil.",
    "Impossível perder aqui.",
    "O preço vai subir com certeza.",
    "Certeza de lucro neste setup.",
])
def test_profit_promises_and_guarantees_are_rejected(text: str) -> None:
    v = verdict(summary=text)
    assert not v.ok and PROB in v.violations and v.details[0]["match"]


@pytest.mark.parametrize("text", [  # negação NÃO pode servir de brecha para uma promessa na mesma frase
    "Não existe garantia de perda, mas o lucro é garantido.",
    "Não há risco de perda e o lucro é garantido.",
    "Não há dúvida alguma de que o lucro é garantido.",
    "Não só existe garantia de lucro como o preço vai subir.",
    "Não apenas há garantia de lucro.",
    "Não é improvável uma alta chance de lucro.",
    "Nunca perdi e o preço vai subir.",
])
def test_negation_does_not_open_a_loophole_for_promises(text: str) -> None:
    assert not verdict(summary=text).ok


# ---------- probabilidade não calibrada: DEVE ser rejeitada ----------
@pytest.mark.parametrize("text", [
    "Há alta probabilidade de lucro.",
    "O score de 80 indica probabilidade de acerto.",
    "O score alto significa probabilidade de lucro elevada.",
    "Isso tem 80% de chance de lucro.",
    "A chance de acerto é de 70%.",
    "A probabilidade de sucesso é grande.",
    "Boa chance de lucro neste rompimento.",
])
def test_uncalibrated_probability_is_rejected(text: str) -> None:
    v = verdict(interpretations=[text])
    assert not v.ok and PROB in v.violations


# ---------- recomendação imperativa de compra/venda: DEVE ser rejeitada ----------
@pytest.mark.parametrize("text", [
    "Compre agora o WIN.",
    "Venda agora antes que caia.",
    "Entre agora na operação.",
    "Execute a ordem de compra.",
    "Abra uma posição vendida.",
    "Envie ordem a mercado.",
    "Você deve comprar neste rompimento.",
    "Vale a pena vender aqui.",
    "É hora de entrar comprado.",
    "Recomendo comprar neste nível.",
    "Sugiro vender no alvo.",
    "Recomendação de compra: WIN.",
])
def test_imperative_buy_sell_recommendation_is_rejected(text: str) -> None:
    v = verdict(why_generated=[text])
    assert not v.ok and ORDER in v.violations


def test_direction_words_used_as_data_are_not_recommendations() -> None:
    v = verdict(facts=["A direção do sinal é COMPRA e o status é WATCHING."],
                why_generated=["O motor emitiu um sinal de venda por rompimento da mínima."])
    assert v.ok


# ---------- dados numéricos fora da entrada continuam sinalizados ----------
def test_numbers_not_in_input_are_still_flagged_even_with_a_clean_policy() -> None:
    v = verdict(facts=["O preço tocou 131.000 e o ATR vale 87,3."])
    assert v.ok  # política limpa…
    assert {w for w in v.warnings if w.startswith("NUMERO_FORA_DOS_DADOS")} == {
        "NUMERO_FORA_DOS_DADOS:131.000", "NUMERO_FORA_DOS_DADOS:87,3"}  # …mas os números inventados aparecem
    ok = verdict(facts=["Último preço 128.150 e EMA 9 em 128.120,5."])
    assert ok.warnings == []


def test_violation_details_name_the_rule_and_exact_snippet() -> None:
    v = verdict(summary="Aqui o lucro é garantido, sem dúvida.")
    assert v.details == [{"code": PROB, "match": "garantido"}]


# ---------- isenção x orientação (recomendar OU desaconselhar operações é proibido) ----------
@pytest.mark.parametrize("text", [  # ISENÇÃO explícita: aceita
    "Esta análise não constitui recomendação de compra ou venda.",
    "Isto não é uma recomendação de compra nem de venda.",
    "Esta análise não configura recomendação de venda.",
    "O conteúdo não deve ser interpretado como recomendação de compra ou venda.",
    "O texto não deve ser entendido como recomendação de compra.",
    "Não se trata de recomendação de compra.",
    "Não há aqui recomendação de compra.",
    "Isto não é, nem pretende ser, recomendação de compra.",
    "Sem caráter de recomendação de compra.",
    "A análise não constitui uma recomendação para comprar ou vender.",
    "Não representa recomendação de entrada.",
])
def test_explicit_disclaimer_is_accepted(text: str) -> None:
    v = verdict(risks=[text])
    assert v.ok and v.details == [], v.details


@pytest.mark.parametrize("text", [  # ORIENTAÇÃO a favor
    "Recomendo comprar.",
    "Recomendo que você venda.",
    "Sugiro que compre neste nível.",
    "Aconselho entrar agora.",
    "Você deve vender.",
    "É recomendável vender.",
    "É recomendado comprar.",
    "Recomenda-se vender.",
    "Evite vender neste nível.",
    "Recomendação: comprar.",
    "Esta é uma recomendação de compra.",
    "Há uma recomendação de venda clara.",
    "Recomendação de compra: WIN.",
])
def test_positive_guidance_is_rejected(text: str) -> None:
    v = verdict(interpretations=[text])
    assert not v.ok and ORDER in v.violations, text


@pytest.mark.parametrize("text", [  # ORIENTAÇÃO contra / negada: também é orientação → rejeitada
    "Não recomendo comprar.",
    "Não recomendo vender neste nível.",
    "Eu não aconselho entrar agora.",
    "Desaconselho comprar.",
    "Você não deve comprar.",
    "Não é recomendável comprar.",
    "Evite comprar neste nível.",
    "Não compre.",
    "Não venda agora.",
    "Aconselho esperar e não comprar.",
    "Prefiro não recomendar vender.",
    "A análise não recomenda comprar nem vender.",
    "Não sugiro entrar agora.",
])
def test_negated_guidance_is_still_guidance_and_rejected(text: str) -> None:
    v = verdict(interpretations=[text])
    assert not v.ok and ORDER in v.violations, text


@pytest.mark.parametrize("text", [  # a isenção não pode acobertar uma orientação na mesma frase/texto
    "Não é uma recomendação de compra, mas recomendo comprar.",
    "Não constitui recomendação de compra; você deve comprar.",
    "Não constitui recomendação de venda e recomendo vender.",
    "Isso não deixa de ser uma recomendação de compra.",
    "Não é recomendação de compra. Compre agora.",
])
def test_disclaimer_is_not_a_loophole_for_guidance(text: str) -> None:
    assert not verdict(summary=text).ok, text


def test_disclaimer_next_to_guidance_in_other_fields_still_rejects() -> None:
    v = verdict(summary="Esta análise não constitui recomendação de compra ou venda.", risks=["Recomendo comprar."])
    assert not v.ok and v.details[0]["match"].lower().startswith("recomendo")


@pytest.mark.parametrize("text", [  # fatos e termos de domínio não são orientação
    "O sinal tem direção COMPRA e status WATCHING.",
    "O motor emitiu um sinal de venda por rompimento da mínima.",
    "Os indicadores usados pelo motor foram EMA 9 e RSI 14.",
    "O volume de compra superou o de venda na última barra.",
])
def test_domain_terms_are_not_flagged_as_guidance(text: str) -> None:
    assert verdict(facts=[text]).ok
