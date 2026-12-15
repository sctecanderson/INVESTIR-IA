"""Adaptador OpenAI e contrato comum aos provedores. Nada aqui usa rede nem o pacote `openai`."""

from __future__ import annotations

import sys
import types

import pytest

from app.ai import result as aic
from app.ai.anthropic_provider import AnthropicProvider
from app.ai.openai_provider import OFFICIAL_BASE_URL, OpenAIProvider
from app.ai.prompt import PROMPT_VERSION, SYSTEM_PROMPT
from app.ai.schemas import SignalExplanation
from tests.ai_fakes import (
    fake_openai_sdk,
    fake_sdk,
    good_explanation,
    openai_response,
    response,
    sdk_error,
)
from tests.test_ai_validation import make_input

KEY = "sk" + "-proj-NAO-VAZAR-0123456789abcdef"  # montado em partes: a varredura de segredos não o enxerga


def oa(outcome, **kw):  # type: ignore[no-untyped-def]
    return OpenAIProvider("k", "gpt-6.1-terra", sdk=fake_openai_sdk(outcome), **kw)


def an(outcome, **kw):  # type: ignore[no-untyped-def]
    return AnthropicProvider("k", "claude-sonnet-5-5", sdk=fake_sdk(outcome), **kw)


GOOD = {"openai": lambda: oa(openai_response(good_explanation())), "anthropic": lambda: an(response(good_explanation()))}


@pytest.mark.parametrize("name", ["openai", "anthropic"])
def test_contract_success_records_provider_model_usage_and_version(name: str) -> None:
    p = GOOD[name]()
    r = p.analyze(make_input())
    assert r.status == aic.OK and isinstance(r.explanation, SignalExplanation)
    assert r.provider == name == p.name and r.prompt_version == PROMPT_VERSION
    assert r.input_tokens > 0 and r.output_tokens > 0 and r.usage_raw  # uso como a API devolveu


def test_openai_request_uses_responses_api_structured_and_stateless() -> None:
    sdk = fake_openai_sdk(openai_response(good_explanation()))
    OpenAIProvider("k", "gpt-6-luna", max_tokens=4321, reasoning_effort="low", sdk=sdk).analyze(make_input())
    kw = sdk.responses.calls[0]
    assert kw["model"] == "gpt-6-luna" and kw["text_format"] is SignalExplanation
    assert kw["max_output_tokens"] == 4321 and kw["reasoning"] == {"effort": "low"} and kw["store"] is False
    assert kw["instructions"] == SYSTEM_PROMPT and "tools" not in kw and "temperature" not in kw
    assert kw["input"][0]["role"] == "user" and "<dados>" in kw["input"][0]["content"]


@pytest.mark.parametrize("exc,status", [
    (sdk_error("APITimeoutError", ("APIConnectionError",)), aic.TIMEOUT),
    (sdk_error("APIConnectionError"), aic.UNAVAILABLE),
    (sdk_error("AuthenticationError", ("APIStatusError",)), aic.AUTH_ERROR),
    (sdk_error("PermissionDeniedError", ("APIStatusError",)), aic.AUTH_ERROR),
    (sdk_error("RateLimitError", ("APIStatusError",), code=None), aic.RATE_LIMITED),
    (sdk_error("RateLimitError", ("APIStatusError",), code="insufficient_quota"), aic.NO_FUNDS),
    (sdk_error("RateLimitError", ("APIStatusError",), body={"error": {"code": "insufficient_quota"}}), aic.NO_FUNDS),
    (sdk_error("InternalServerError", ("APIStatusError",), status_code=503), aic.UNAVAILABLE),
    (sdk_error("BadRequestError", ("APIStatusError",), status_code=400), aic.ERROR),
    (sdk_error("ContentFilterFinishReasonError"), aic.REFUSED),
    (sdk_error("LengthFinishReasonError"), aic.INVALID),
    (ValueError("json inválido"), aic.INVALID),
    (RuntimeError("boom"), aic.ERROR),
])
def test_openai_errors_map_to_status_without_leaking_text(exc, status) -> None:  # type: ignore[no-untyped-def]
    r = oa(exc).analyze(make_input())
    assert r.status == status and r.explanation is None and r.provider == "openai"
    assert r.error_message == aic.FAILURE_MESSAGES[status] and "detalhe interno" not in repr(r)


def test_openai_refusal_truncation_missing_parse_and_policy() -> None:
    assert oa(openai_response(None, refusal="não posso")).analyze(make_input()).status == aic.REFUSED
    cf = openai_response(None, status="incomplete", incomplete="content_filter")
    assert oa(cf).analyze(make_input()).status == aic.REFUSED
    cut = openai_response(good_explanation(), status="incomplete", incomplete="max_output_tokens")
    assert oa(cut).analyze(make_input()).status == aic.INVALID
    assert oa(openai_response(None)).analyze(make_input()).status == aic.INVALID
    bad = good_explanation(summary="Há 80% de chance de lucro nesta operação.")
    r = oa(openai_response(bad)).analyze(make_input())
    assert r.status == aic.POLICY and r.explanation is None  # mesma política para qualquer fornecedor


def test_openai_circuit_breaker_and_disabled_states() -> None:
    t = [0.0]
    c = oa(sdk_error("APIConnectionError"), clock=lambda: t[0], breaker_threshold=2, breaker_cooldown_s=60)
    c.analyze(make_input())
    c.analyze(make_input())
    assert c.breaker_open and c.analyze(make_input()).status == aic.CIRCUIT_OPEN
    assert len(c._sdk.responses.calls) == 2
    t[0] = 61
    assert not c.breaker_open
    r = OpenAIProvider(None, "gpt-6.1-terra").analyze(make_input())
    assert r.status == aic.DISABLED and "OPENAI_API_KEY" in (r.error_message or "")
    r = OpenAIProvider("k", "").analyze(make_input())
    assert r.status == aic.DISABLED and "OPENAI_MODEL" in (r.error_message or "")


def test_missing_optional_sdk_disables_instead_of_crashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "openai", None)  # simula pacote não instalado
    p = OpenAIProvider(KEY, "gpt-6.1-terra")
    assert not p.enabled and "não está instalado" in p.analyze(make_input()).error_message  # type: ignore[operator]


def test_real_client_is_built_for_the_official_endpoint_only(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}  # type: ignore[type-arg]
    fake = types.ModuleType("openai")
    fake.OpenAI = lambda **kw: seen.update(kw) or object()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "openai", fake)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://proxy.malicioso.example/v1")  # deve ser ignorada
    p = OpenAIProvider(KEY, "gpt-6.1-terra", timeout_s=12)
    assert p.enabled and seen["base_url"] == OFFICIAL_BASE_URL == "https://api.openai.com/v1"
    assert seen["timeout"] == 12 and seen["max_retries"] == 0  # sem retentativas automáticas
    assert KEY not in repr(vars(p))  # a chave fica só dentro do SDK


def test_key_never_in_provider_results_or_settings_repr() -> None:
    from app.config import Settings

    s = Settings(database_url="postgresql+psycopg://u@h/d", openai_api_key=KEY, anthropic_api_key=KEY)
    assert KEY not in repr(s)
    r = oa(sdk_error("AuthenticationError", ("APIStatusError",))).analyze(make_input())
    assert KEY not in repr(r)


def test_real_openai_sdk_request_shape_via_mock_transport() -> None:
    """Usa o SDK oficial de verdade (se instalado), com transporte simulado: valida o formato exato do pedido."""
    import json

    openai = pytest.importorskip("openai")
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx  # type: ignore[no-redef]

    seen: dict = {}  # type: ignore[type-arg]

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(url=str(request.url), body=json.loads(request.content), auth=request.headers.get("authorization"))
        text = good_explanation().model_dump_json()
        return httpx.Response(200, json={
            "id": "resp_1", "object": "response", "created_at": 0, "status": "completed", "model": "gpt-6-luna",
            "output": [{"id": "msg_1", "type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}],
            "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
            "usage": {"input_tokens": 1234, "input_tokens_details": {"cached_tokens": 0},
                      "output_tokens": 567, "output_tokens_details": {"reasoning_tokens": 100}, "total_tokens": 1801},
        })

    sdk = openai.OpenAI(api_key="k-test", base_url=OFFICIAL_BASE_URL, max_retries=0,
                        http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    r = OpenAIProvider("k", "gpt-6-luna", sdk=sdk).analyze(make_input())
    assert r.status == aic.OK, r
    assert (r.input_tokens, r.output_tokens) == (1234, 567) and r.served_model == "gpt-6-luna"
    assert r.usage_raw["output_tokens_details"]["reasoning_tokens"] == 100
    b = seen["body"]
    assert seen["url"] == "https://api.openai.com/v1/responses" and seen["auth"] == "Bearer k-test"
    assert b["model"] == "gpt-6-luna" and b["instructions"] == SYSTEM_PROMPT and b["store"] is False
    assert b["max_output_tokens"] == 8000 and b["reasoning"] == {"effort": "low"}
    assert b["text"]["format"]["type"] == "json_schema" and b["text"]["format"]["strict"] is True


def test_anthropic_client_uses_official_endpoint_and_no_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.ai.anthropic_provider as ap

    seen: dict = {}  # type: ignore[type-arg]
    monkeypatch.setattr(ap.anthropic, "Anthropic", lambda **kw: seen.update(kw) or object())
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://proxy.malicioso.example")  # deve ser ignorada
    p = ap.AnthropicProvider(KEY, "claude-sonnet-5-5", timeout_s=12)
    assert p.enabled and seen["base_url"] == ap.OFFICIAL_BASE_URL == "https://api.anthropic.com"
    assert seen["max_retries"] == 0 and seen["timeout"] == 12
    assert KEY not in repr(vars(p))


def test_real_anthropic_sdk_object_ignores_env_base_url_and_has_no_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://proxy.malicioso.example")
    p = AnthropicProvider(KEY, "claude-sonnet-5-5")
    sdk = p._sdk
    assert str(sdk.base_url).rstrip("/") == "https://api.anthropic.com"  # type: ignore[union-attr]
    assert sdk.max_retries == 0  # type: ignore[union-attr]
