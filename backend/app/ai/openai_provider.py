"""Adaptador OpenAI com saída estruturada. O SDK `openai` é OPCIONAL e só é importado ao criar o cliente real.

A chave é enviada exclusivamente a `OFFICIAL_BASE_URL`; `OPENAI_BASE_URL` do ambiente é ignorada de propósito.
Os erros são classificados pelo NOME da classe (sem importar o SDK), o que mantém o módulo testável sem a dependência.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from app.ai.prompt import SYSTEM_PROMPT, render_user_message
from app.ai.provider import BaseProvider, RawResponse, usage_dict
from app.ai.result import (
    AUTH_ERROR,
    ERROR,
    INVALID,
    NO_FUNDS,
    RATE_LIMITED,
    REFUSED,
    TIMEOUT,
    UNAVAILABLE,
)
from app.ai.schemas import AnalysisInput, SignalExplanation

OFFICIAL_BASE_URL = "https://api.openai.com/v1"


def _error_code(exc: Exception) -> str | None:
    code = getattr(exc, "code", None)
    if isinstance(code, str):
        return code
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and isinstance(err.get("code"), str):
            return str(err["code"])
    return None


class OpenAIProvider(BaseProvider):
    name = "openai"

    def __init__(
        self,
        api_key: str | None,
        model: str,
        timeout_s: float = 45.0,
        max_tokens: int = 8000,
        sdk: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
        breaker_threshold: int = 3,
        breaker_cooldown_s: float = 60.0,
    ) -> None:
        reason = "IA desabilitada: OPENAI_API_KEY não configurada no servidor."
        if not model:
            sdk, reason = None, "IA desabilitada: OPENAI_MODEL não definido no servidor."
        elif sdk is None and api_key:
            try:
                import openai  # import tardio: dependência opcional
            except ImportError:
                reason = "IA desabilitada: o SDK `openai` não está instalado no servidor."
            else:
                sdk = openai.OpenAI(api_key=api_key, base_url=OFFICIAL_BASE_URL, timeout=timeout_s, max_retries=1)
        super().__init__(model, sdk, max_tokens, clock, breaker_threshold, breaker_cooldown_s)
        self.disabled_message = reason

    def _call(self, inp: AnalysisInput) -> RawResponse:
        resp = self._sdk.chat.completions.parse(  # type: ignore[union-attr]
            model=self.model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": render_user_message(inp)},
            ],
            response_format=SignalExplanation,
            max_completion_tokens=self.max_tokens,
        )
        choice = resp.choices[0]
        msg = choice.message
        finish = getattr(choice, "finish_reason", None)
        usage = getattr(resp, "usage", None)
        return RawResponse(
            parsed=getattr(msg, "parsed", None),
            refused=bool(getattr(msg, "refusal", None)) or finish == "content_filter",
            truncated=finish == "length", stop_reason=finish, served_model=getattr(resp, "model", None),
            input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "completion_tokens", 0) or 0), usage_raw=usage_dict(usage),
        )

    def _classify(self, exc: Exception) -> str:
        names = {c.__name__ for c in type(exc).__mro__}
        if "APITimeoutError" in names:  # subclasse de APIConnectionError: testar antes
            return TIMEOUT
        if names & {"AuthenticationError", "PermissionDeniedError"}:
            return AUTH_ERROR
        if "RateLimitError" in names:
            return NO_FUNDS if _error_code(exc) == "insufficient_quota" else RATE_LIMITED
        if "APIConnectionError" in names:
            return UNAVAILABLE
        if "ContentFilterFinishReasonError" in names:
            return REFUSED
        if "LengthFinishReasonError" in names:
            return INVALID
        if "APIStatusError" in names:
            return UNAVAILABLE if getattr(exc, "status_code", 0) >= 500 else ERROR
        if isinstance(exc, ValueError):
            return INVALID
        return ERROR
