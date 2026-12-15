"""Informações ausentes: a lista do servidor é a oficial; o modelo não a inventa, altera nem duplica."""

from __future__ import annotations

from app.ai.anthropic_provider import AnthropicProvider
from app.services.analysis import MODEL_MISSING_KEY, SIMULATED_NOTE, UNAVAILABLE_INFO, official_missing
from tests.ai_fakes import fake_sdk, good_explanation, response
from tests.helpers import ScriptedProvider, breakout_session, history_then
from tests.test_ai_validation import make_input

V = "/api/v1"
# o que o gpt-6-luna devolveu de verdade (o servidor somava + duplicava + escrevia "(não fornecido à IA)")
MODEL_LIST = ["notícias e comunicados (não fornecido à IA)", "Notícias e comunicados.",
              "Calendário econômico e eventos macro.", "Dados reais de mercado; a fonte é simulada.",
              "Informação inventada pelo modelo: balanço da empresa X."]


def _setup(make_client, expl):  # type: ignore[no-untyped-def]
    ai = AnthropicProvider("k", "claude-sonnet-5-5", sdk=fake_sdk(response(expl)))
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=ai)
    c.post(f"{V}/signals/evaluate")
    return c, c.get(f"{V}/signals").json()["data"][0]["id"]


def test_official_list_is_built_by_the_server_without_odd_suffixes() -> None:
    inp = make_input()  # make_input só preenche last_close, ema9 e rsi14
    out = official_missing(inp)
    assert out[0] == "Notícias"  # unavailable=("notícias",): primeira letra maiúscula, sem sufixo
    assert "Dado indisponível: VWAP" in out and "Dado indisponível: ATR 14" in out
    assert "Dado indisponível: último preço" not in out  # presente na entrada ⇒ não é ausência
    assert not any("não fornecido à IA" in x or "(indicador indisponível)" in x for x in out)
    assert len(out) == len(set(out))  # sem duplicatas


def test_simulated_source_note_only_when_the_source_is_simulated() -> None:
    sim = make_input()
    real = sim.model_copy(update={"data": sim.data.model_copy(update={"mode": "REALTIME"}),
                                  "unavailable": UNAVAILABLE_INFO})
    assert SIMULATED_NOTE not in real.unavailable
    assert not any("simulada" in x for x in official_missing(real))


def test_model_list_is_replaced_not_merged_and_invented_items_never_reach_the_user(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client, good_explanation(missing_information=MODEL_LIST))
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    miss = r["explanation"]["missingInformation"]
    assert miss[:5] == ["Notícias e comunicados", "Calendário econômico e eventos macro",
                        "Livro de ofertas e fluxo de ordens", "Correlação com outros ativos",
                        "Dados reais de mercado (a fonte é simulada)"]
    assert not any("balanço" in x or "inventada" in x for x in miss)  # nada que o modelo inventou
    assert not any("(não fornecido à IA)" in x for x in miss) and len(miss) == len(set(miss))
    assert all(x.startswith("Dado indisponível: ") for x in miss[5:])  # depois dos 5 itens fixos, só indicadores sem valor
    assert "modelMissingInformation" not in r["explanation"] and MODEL_MISSING_KEY not in r["explanation"]
    assert "balanço" not in c.get(f"{V}/signals/{sid}/analysis").text  # nem pelo GET

    from sqlalchemy import text

    with engine.connect() as cn:  # auditoria: a lista original do modelo foi preservada, separada da oficial
        res = cn.execute(text("SELECT result_json FROM ai_analyses")).scalar()
    assert res[MODEL_MISSING_KEY] == MODEL_LIST and res["missing_information"] == miss


def test_facts_interpretations_and_missing_stay_separate(make_client) -> None:  # type: ignore[no-untyped-def]
    expl = good_explanation(facts=["Fato A."], interpretations=["Interpretação B."], missing_information=["Falta C."])
    c, sid = _setup(make_client, expl)
    e = c.post(f"{V}/signals/{sid}/analysis").json()["explanation"]
    assert e["facts"] == ["Fato A."] and e["interpretations"] == ["Interpretação B."]  # intocados
    assert "Falta C." not in e["missingInformation"] and "Fato A." not in e["missingInformation"]
    assert e["sufficiency"] and e["summary"] and e["risks"] and e["invalidation"]  # demais campos preservados
