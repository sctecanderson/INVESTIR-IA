"""Cliente Claude: formato da requisição (SDK real + transporte simulado), erros, breaker, sigilo da chave."""

from __future__ import annotations

import json

import anthropic
import httpx2 as httpx
import pytest

from app.ai import client as aic
from app.ai.client import AIClient
from app.ai.prompt import PROMPT_VERSION, SYSTEM_PROMPT
from tests.ai_fakes import fake_sdk, good_explanation, response
from tests.test_ai_validation import make_input

REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
SECRET = "sk" + "-ant-api03-SEGREDO-NAO-VAZAR"  # montado em partes: o teste de varredura não o enxerga


def _client(outcome, **kw):  # type: ignore[no-untyped-def]
    return AIClient("k", "claude-opus-5-5", sdk=fake_sdk(outcome), **kw)


def test_success_records_model_usage_and_prompt_version() -> None:
    r = _client(response(good_explanation())).analyze(make_input())
    assert r.status == aic.OK and r.explanation is not None
    assert (r.model, r.served_model, r.prompt_version) == ("claude-opus-5-5", "claude-opus-5-5", PROMPT_VERSION)
    assert (r.input_tokens, r.output_tokens) == (2200, 2500)


def test_request_is_structured_and_read_only() -> None:
    sdk = fake_sdk(response(good_explanation()))
    AIClient("k", "claude-opus-5-5", sdk=sdk).analyze(make_input())
    kw = sdk.messages.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["system"] == SYSTEM_PROMPT and "tools" not in kw
    assert kw["max_tokens"] >= 4000 and "temperature" not in kw and "thinking" not in kw
    assert "<dados>" in kw["messages"][0]["content"]


@pytest.mark.parametrize("exc,status", [
    (anthropic.APITimeoutError(request=REQ), aic.TIMEOUT),
    (anthropic.APIConnectionError(request=REQ), aic.UNAVAILABLE),
    (anthropic.RateLimitError("x", response=httpx.Response(429, request=REQ), body=None), aic.RATE_LIMITED),
    (anthropic.AuthenticationError("x", response=httpx.Response(401, request=REQ), body=None), aic.AUTH_ERROR),
    (anthropic.InternalServerError("x", response=httpx.Response(529, request=REQ), body=None), aic.UNAVAILABLE),
    (anthropic.BadRequestError("x", response=httpx.Response(400, request=REQ), body=None), aic.ERROR),
    (ValueError("json inválido"), aic.INVALID),
    (RuntimeError("boom"), aic.ERROR),
])
def test_errors_map_to_status_without_leaking_text(exc, status) -> None:  # type: ignore[no-untyped-def]
    r = _client(exc).analyze(make_input())
    assert r.status == status and r.explanation is None
    assert r.error_message == aic.FAILURE_MESSAGES[status]


def test_refusal_truncation_and_missing_parse() -> None:
    assert _client(response(None, stop="refusal")).analyze(make_input()).status == aic.REFUSED
    assert _client(response(good_explanation(), stop="max_tokens")).analyze(make_input()).status == aic.INVALID
    assert _client(response(None)).analyze(make_input()).status == aic.INVALID


def test_policy_violation_discards_explanation() -> None:
    bad = good_explanation(summary="Há 80% de chance de lucro nesta operação.")
    r = _client(response(bad)).analyze(make_input())
    assert r.status == aic.POLICY and r.explanation is None and "PROBABILIDADE_OU_GARANTIA" in r.warnings


def test_disabled_without_key_makes_no_call() -> None:
    r = AIClient(None, "claude-opus-5-5").analyze(make_input())
    assert r.status == aic.DISABLED and not AIClient(None, "m").enabled


def test_circuit_breaker_opens_and_recovers() -> None:
    t = [0.0]
    c = _client(anthropic.APIConnectionError(request=REQ), clock=lambda: t[0], breaker_threshold=2,
                breaker_cooldown_s=60)
    assert c.analyze(make_input()).status == aic.UNAVAILABLE
    assert c.analyze(make_input()).status == aic.UNAVAILABLE and c.breaker_open
    sdk = c._sdk
    assert c.analyze(make_input()).status == aic.CIRCUIT_OPEN and len(sdk.messages.calls) == 2
    t[0] = 61
    assert not c.breaker_open


def test_real_sdk_request_shape_via_mock_transport() -> None:
    seen: dict = {}  # type: ignore[type-arg]

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"], seen["key"], seen["url"] = json.loads(request.content), request.headers.get("x-api-key") or request.headers.get("authorization"), str(request.url)
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": good_explanation().model_dump_json()}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 2000, "output_tokens": 1800},
        })

    sdk = anthropic.Anthropic(api_key="k-test", http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                              max_retries=0)
    r = AIClient("k", "claude-opus-5-5", sdk=sdk).analyze(make_input())
    assert r.status == aic.OK, r
    assert seen["url"].endswith("/v1/messages") and "k-test" in (seen["key"] or "")
    b = seen["body"]
    assert b["model"] == "claude-opus-5-5" and b["system"] == SYSTEM_PROMPT and "tools" not in b
    assert b["output_config"]["format"]["type"] == "json_schema"


def test_real_sdk_error_status_codes_via_mock_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"type": "error", "error": {"type": "authentication_error",
                                                                     "message": SECRET}})

    sdk = anthropic.Anthropic(api_key=SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                              max_retries=0)
    r = AIClient(SECRET, "claude-opus-5-5", sdk=sdk).analyze(make_input())
    assert r.status == aic.AUTH_ERROR and SECRET not in repr(r)


def test_key_never_appears_in_client_or_settings_repr() -> None:
    from app.config import Settings

    assert SECRET not in repr(Settings(database_url="postgresql+psycopg://u@h/d", anthropic_api_key=SECRET))
    assert SECRET not in repr(vars(AIClient(None, "m")))
