"""Contrato de provedor de IA e fluxo comum. Cada fornecedor implementa só `_call` e `_classify`."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.ai.breaker import Breaker
from app.ai.prompt import SYSTEM_PROMPT, render_user_message
from app.ai.result import (
    CIRCUIT_OPEN,
    DISABLED,
    FAILURE_MESSAGES,
    INVALID,
    OK,
    POLICY,
    REFUSED,
    AnalysisResult,
)
from app.ai.schemas import AnalysisInput, SignalExplanation
from app.ai.validation import check_explanation


class AnalysisProvider(Protocol):
    """O que o restante do sistema conhece de um fornecedor de IA."""

    name: str
    model: str
    max_tokens: int

    @property
    def enabled(self) -> bool: ...
    @property
    def breaker_open(self) -> bool: ...
    def estimate_input_tokens(self, inp: AnalysisInput) -> int: ...
    def analyze(self, inp: AnalysisInput) -> AnalysisResult: ...


@dataclass
class RawResponse:
    """Resposta já normalizada pelo adaptador, sem tipos do SDK."""

    parsed: Any
    refused: bool = False
    truncated: bool = False
    stop_reason: str | None = None
    served_model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    usage_raw: dict[str, Any] = field(default_factory=dict)


def usage_dict(usage: Any) -> dict[str, Any]:
    """Uso como a API devolveu (JSON puro), sem inventar campos."""
    if usage is None:
        return {}
    if hasattr(usage, "model_dump"):
        try:
            return dict(usage.model_dump(mode="json", exclude_none=True))
        except Exception:
            return {}
    return {k: v for k, v in vars(usage).items() if isinstance(v, (int, float, str, bool))}


class BaseProvider:
    name = "base"
    disabled_message = FAILURE_MESSAGES[DISABLED]

    def __init__(
        self,
        model: str,
        sdk: Any | None,
        max_tokens: int,
        clock: Callable[[], float] = time.monotonic,
        breaker_threshold: int = 3,
        breaker_cooldown_s: float = 60.0,
    ) -> None:
        self.model, self.max_tokens, self._sdk, self._clock = model, max_tokens, sdk, clock
        self._breaker = Breaker(clock, breaker_threshold, breaker_cooldown_s)

    # ---- implementados pelos adaptadores ----
    def _call(self, inp: AnalysisInput) -> RawResponse:
        raise NotImplementedError

    def _classify(self, exc: Exception) -> str:
        raise NotImplementedError

    # ---- comum ----
    @property
    def enabled(self) -> bool:
        return self._sdk is not None

    @property
    def breaker_open(self) -> bool:
        return self._breaker.is_open

    def estimate_input_tokens(self, inp: AnalysisInput) -> int:
        """Estimativa conservadora (≈3 caracteres por token em pt-BR + JSON) usada só no pré-cheque de orçamento."""
        return len(SYSTEM_PROMPT + render_user_message(inp)) // 3 + 256

    def _mk(self, status: str, **kw: Any) -> AnalysisResult:
        return AnalysisResult(
            status=status, model=self.model, provider=self.name, error_message=FAILURE_MESSAGES.get(status), **kw
        )

    def _fail(self, status: str, started: float) -> AnalysisResult:
        if status not in (REFUSED, POLICY):  # recusa/política não indicam indisponibilidade da API
            self._breaker.record_failure()
        # mensagem fixa: nunca repassa texto da exceção (poderia conter cabeçalhos/credenciais)
        return self._mk(status, latency_ms=int((self._clock() - started) * 1000))

    def analyze(self, inp: AnalysisInput) -> AnalysisResult:
        started = self._clock()
        if self._sdk is None:
            return AnalysisResult(
                status=DISABLED, model=self.model, provider=self.name, error_message=self.disabled_message
            )
        if self.breaker_open:
            return self._mk(CIRCUIT_OPEN)
        try:
            raw = self._call(inp)
        except Exception as exc:
            return self._fail(self._classify(exc), started)

        latency = int((self._clock() - started) * 1000)

        def result(status: str, **kw: Any) -> AnalysisResult:
            return self._mk(
                status, served_model=raw.served_model, stop_reason=raw.stop_reason,
                input_tokens=raw.input_tokens, output_tokens=raw.output_tokens, latency_ms=latency,
                usage_raw=raw.usage_raw, **kw,
            )

        if raw.refused:
            return result(REFUSED)
        if raw.truncated or not isinstance(raw.parsed, SignalExplanation):
            self._breaker.record_failure()
            return result(INVALID)
        verdict = check_explanation(raw.parsed, inp)
        if not verdict.ok:
            return result(POLICY, warnings=verdict.violations, rejected=raw.parsed, violation_details=verdict.details)
        self._breaker.record_success()
        return result(OK, explanation=raw.parsed, warnings=verdict.warnings)
