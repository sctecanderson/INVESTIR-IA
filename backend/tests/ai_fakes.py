"""SDKs falsos para testar a camada de IA sem rede e sem gastar tokens."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.ai.schemas import SignalExplanation


def good_explanation(**kw: Any) -> SignalExplanation:
    base: dict[str, Any] = dict(  # noqa: C408
        sufficiency="PARCIAL", summary="Rompimento da faixa de abertura com volume acima da média.",
        context="Regime de tendência segundo o motor.", trend="EMA 9 acima da EMA 21.",
        why_generated=["O preço rompeu a máxima da faixa de abertura."], supporting_factors=["Volume relativo elevado."],
        indicators=["RSI 14 em zona intermediária."], risks=["Dados simulados; sem notícias."],
        invalidation=["Fechamento abaixo do stop."], facts=["O sinal está em observação."],
        interpretations=["O contexto parece favorável, mas sem confirmação externa."],
        missing_information=["Contexto macro não avaliado."],
    )
    return SignalExplanation(**(base | kw))


class FakeMessages:
    def __init__(self, outcome: Any) -> None:
        self.outcome, self.calls = outcome, []

    def parse(self, **kw: Any) -> Any:
        self.calls.append(kw)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def response(parsed: Any, stop: str = "end_turn", in_tok: int = 2200, out_tok: int = 2500,
             model: str = "claude-opus-5-5") -> Any:
    return SimpleNamespace(parsed_output=parsed, stop_reason=stop, model=model,
                           usage=SimpleNamespace(input_tokens=in_tok, output_tokens=out_tok))


def fake_sdk(outcome: Any) -> Any:
    return SimpleNamespace(messages=FakeMessages(outcome))


# ---------- OpenAI (SDK falso, Responses API: nenhum pacote real é necessário) ----------
class FakeResponses:
    def __init__(self, outcome: Any) -> None:
        self.outcome, self.calls = outcome, []

    def parse(self, **kw: Any) -> Any:
        self.calls.append(kw)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def openai_response(parsed: Any, status: str = "completed", incomplete: str | None = None, refusal: str | None = None,
                    in_tok: int = 1500, out_tok: int = 800, model: str = "gpt-6-luna") -> Any:
    content = [SimpleNamespace(type="refusal", refusal=refusal)] if refusal else [SimpleNamespace(type="output_text")]
    return SimpleNamespace(
        output_parsed=parsed, status=status, model=model, output=[SimpleNamespace(type="message", content=content)],
        incomplete_details=SimpleNamespace(reason=incomplete) if incomplete else None,
        usage=SimpleNamespace(input_tokens=in_tok, output_tokens=out_tok),
    )


def fake_openai_sdk(outcome: Any) -> Any:
    return SimpleNamespace(responses=FakeResponses(outcome))


def sdk_error(name: str, bases: tuple[str, ...] = (), **attrs: Any) -> Exception:
    """Exceção com o NOME de classe do SDK da OpenAI (o adaptador classifica por nome)."""
    base: type = Exception
    for b in bases:  # bases na ordem do mais genérico ao mais específico
        base = type(b, (base,), {})
    exc = type(name, (base,), {})("detalhe interno que não pode vazar")
    for k, v in attrs.items():
        setattr(exc, k, v)
    return exc
