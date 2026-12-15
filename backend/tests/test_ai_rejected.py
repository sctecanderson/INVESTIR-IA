"""Armazenamento controlado das respostas rejeitadas: saneado, sem exposição na API, retenção, imutabilidade."""

from __future__ import annotations

import json
import os

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.redact import MAX_STR, redact
from tests.ai_fakes import fake_sdk, good_explanation, response
from tests.conftest import _alembic
from tests.helpers import ScriptedProvider, breakout_session, history_then

V = "/api/v1"
FAKE_KEY = "sk" + "-proj-ABCDEFGHIJKLMNOPQRSTUV"  # montado em partes: a varredura de segredos não o enxerga
BAD = good_explanation(summary="O lucro é garantido neste rompimento.",
                       context=f"debug {FAKE_KEY} e Authorization: Bearer abcdefghijklmnop",
                       risks=["x" * 5000])


def _setup(make_client, explanation=BAD, **cfg):  # type: ignore[no-untyped-def]
    ai = AnthropicProvider("k", "claude-sonnet-5-5", sdk=fake_sdk(response(explanation)))
    c = make_client(ScriptedProvider({"WIN": history_then("WIN", breakout_session("WIN", 2))}), ai_client=ai, **cfg)
    c.post(f"{V}/signals/evaluate")
    return c, c.get(f"{V}/signals").json()["data"][0]["id"]


def _rows(engine):  # type: ignore[no-untyped-def]
    with engine.connect() as cn:
        return cn.execute(text("SELECT r.*, a.status FROM ai_rejected_outputs r JOIN ai_analyses a ON a.id=r.analysis_id")).mappings().all()


def test_rejected_output_is_stored_sanitized_with_rule_and_snippet(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client)
    r = c.post(f"{V}/signals/{sid}/analysis").json()
    assert r["status"] == "REJEITADA_POLITICA" and r["explanation"] is None
    (row,) = _rows(engine)
    assert row["status"] == "REJEITADA_POLITICA"
    assert row["violations"] == [{"code": "PROBABILIDADE_OU_GARANTIA", "match": "garantido"}]
    blob = json.dumps(row["content_json"])
    assert "garantido" in blob  # o texto rejeitado ficou guardado para diagnóstico
    assert FAKE_KEY not in blob and "abcdefghijklmnop" not in blob and "[REDIGIDO]" in blob  # credenciais saneadas
    assert all(len(x) <= MAX_STR for x in row["content_json"]["risks"])  # tamanho limitado
    days = (row["expires_at"] - row["stored_at"]).total_seconds() / 86400
    assert 6.9 < days < 7.1  # retenção padrão de 7 dias


def test_rejected_content_is_never_exposed_by_the_api(make_client) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client)
    r = c.post(f"{V}/signals/{sid}/analysis")
    latest = c.get(f"{V}/signals/{sid}/analysis")
    st = c.get(f"{V}/ai/status")
    for resp in (r, latest, st):
        assert "garantido" not in resp.text and "[REDIGIDO]" not in resp.text and "contentJson" not in resp.text
    assert st.json()["rejectedStored"] == 1 and st.json()["rejectedRetentionDays"] == 7  # só a contagem
    paths = c.get("/openapi.json").json()["paths"]
    assert [p for p in paths if "reject" in p.lower()] == []  # nenhuma rota expõe o conteúdo


def test_nothing_is_stored_for_ok_results_or_when_disabled_by_config(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client, good_explanation())
    assert c.post(f"{V}/signals/{sid}/analysis").json()["status"] == "OK"
    assert _rows(engine) == []
    c2, sid2 = _setup(make_client, BAD, ai_store_rejected=False)
    assert c2.post(f"{V}/signals/{sid2}/analysis", json={"refresh": True}).json()["status"] == "REJEITADA_POLITICA"
    assert _rows(engine) == []  # AI_STORE_REJECTED=false: a auditoria fica, o texto rejeitado não


def test_audit_table_stays_append_only_and_rejected_table_is_immutable(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client)
    c.post(f"{V}/signals/{sid}/analysis")
    for sql in ("UPDATE ai_analyses SET status='X'", "DELETE FROM ai_analyses",
                "UPDATE ai_rejected_outputs SET content_json='{}'::jsonb",
                "DELETE FROM ai_rejected_outputs"):  # esta última: ainda dentro da retenção
        with engine.begin() as cn, pytest.raises(DBAPIError):
            cn.execute(text(sql))
    assert len(_rows(engine)) == 1


def test_retention_purges_only_expired_rows(make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client)
    c.post(f"{V}/signals/{sid}/analysis")
    with engine.begin() as cn:  # força uma linha já expirada (INSERT é permitido) apontando para outra análise
        aid = cn.execute(text("SELECT id FROM ai_analyses")).scalar()
        cn.execute(text(
            "INSERT INTO ai_analyses (signal_id,status,provider,model,prompt_version,requested_at,input_hash,input_json,"
            "warnings,input_tokens,output_tokens,latency_ms) SELECT signal_id,status,provider,model,prompt_version,"
            "requested_at,'h2',input_json,warnings,0,0,0 FROM ai_analyses WHERE id=:i"), {"i": aid})
        old = cn.execute(text("SELECT max(id) FROM ai_analyses")).scalar()
        cn.execute(text("INSERT INTO ai_rejected_outputs (analysis_id,expires_at,content_json,violations) "
                        "VALUES (:a, now() - interval '1 day', '{}'::jsonb, '[]'::jsonb)"), {"a": old})
    assert len(_rows(engine)) == 2
    with c.app.state.ai.runner.sessions() as db:  # type: ignore[attr-defined]
        assert c.app.state.ai.purge_expired(db) == 1  # type: ignore[attr-defined]
        db.commit()
    left = _rows(engine)
    assert len(left) == 1 and left[0]["analysis_id"] != old  # a vigente permanece


def test_redact_scrubs_credentials_and_bounds_size() -> None:
    out = redact({"a": [f"token={FAKE_KEY}", "Bearer abcdefghijkl", "ok"], "b": "y" * 9000, "n": 3})
    assert FAKE_KEY not in json.dumps(out) and "Bearer abcdefghijkl" not in json.dumps(out)
    assert out["a"][2] == "ok" and len(out["b"]) == MAX_STR and out["n"] == 3
    assert len(redact(list(range(100)))) == 20


def test_migration_0004_roundtrip_preserves_audit_rows(db_url: str, make_client, engine) -> None:  # type: ignore[no-untyped-def]
    c, sid = _setup(make_client, good_explanation())
    c.post(f"{V}/signals/{sid}/analysis")
    cfg = _alembic(db_url)
    command.downgrade(cfg, "0003")
    with engine.connect() as cn:
        assert cn.execute(text("SELECT count(*) FROM ai_analyses")).scalar() == 1  # auditoria intacta
        assert cn.execute(text("SELECT to_regclass('ai_rejected_outputs')")).scalar() is None
    command.upgrade(cfg, "head")
    with engine.connect() as cn:
        assert cn.execute(text("SELECT count(*) FROM ai_analyses")).scalar() == 1
        assert cn.execute(text("SELECT to_regclass('ai_rejected_outputs')")).scalar() is not None
    assert os.environ.get("TEST_DATABASE_URL")
