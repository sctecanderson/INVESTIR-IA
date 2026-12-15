"""Adaptador Anthropic (Claude). Comportamento idêntico ao da etapa 7."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import anthropic

from app.ai.prompt import SYSTEM_PROMPT, render_user_message
from app.ai.provider import BaseProvider, RawResponse, usage_dict
from app.ai.result import AUTH_ERROR, ERROR, INVALID, RATE_LIMITED, TIMEOUT, UNAVAILABLE
from app.ai.schemas import AnalysisInput, SignalExplanation

OFFICIAL_BASE_URL = "https://api.anthropic.com"  # ANTHROPIC_BASE_URL do ambiente é ignorada de propósito


class AnthropicProvider(BaseProvider):
    name = "anthropic"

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
        max_retries: int = 0,  # 0: o SDK nunca repete sozinho (uma tentativa = no máximo uma cobrança)
    ) -> None:
        if sdk is None and api_key:
            sdk = anthropic.Anthropic(
                api_key=api_key, base_url=OFFICIAL_BASE_URL, timeout=timeout_s, max_retries=max_retries
            )
        super().__init__(model, sdk, max_tokens, clock, breaker_threshold, breaker_cooldown_s)
        self.disabled_message = "IA desabilitada: ANTHROPIC_API_KEY não configurada no servidor."

    def _call(self, inp: AnalysisInput) -> RawResponse:
        resp = self._sdk.messages.parse(  # type: ignore[union-attr]
            model=self.model,
            max_tokens=self.max_tokens,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": render_user_message(inp)}],
            output_format=SignalExplanation,
        )
        usage = getattr(resp, "usage", None)
        stop = getattr(resp, "stop_reason", None)
        return RawResponse(
            parsed=getattr(resp, "parsed_output", None), refused=stop == "refusal", truncated=stop == "max_tokens",
            stop_reason=stop, served_model=getattr(resp, "model", None),
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0), usage_raw=usage_dict(usage),
        )

    def _classify(self, exc: Exception) -> str:
        if isinstance(exc, anthropic.APITimeoutError):
            return TIMEOUT
        if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return AUTH_ERROR
        if isinstance(exc, anthropic.RateLimitError):
            return RATE_LIMITED
        if isinstance(exc, anthropic.APIConnectionError):
            return UNAVAILABLE
        if isinstance(exc, anthropic.APIStatusError):
            return UNAVAILABLE if exc.status_code >= 500 or exc.status_code == 529 else ERROR
        if isinstance(exc, ValueError):  # inclui pydantic.ValidationError (JSON fora do esquema)
            return INVALID
        return ERROR
