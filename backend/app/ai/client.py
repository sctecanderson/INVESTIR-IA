"""Cliente Claude: chamada estruturada, erros tipados, timeout, circuit breaker. Nunca vaza a chave."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import anthropic

from app.ai.prompt import PROMPT_VERSION, SYSTEM_PROMPT, render_user_message
from app.ai.schemas import AnalysisInput, SignalExplanation
from app.ai.validation import check_explanation

# Status possíveis de uma análise
OK = "OK"
DISABLED = "DESABILITADA"
TIMEOUT = "TIMEOUT"
UNAVAILABLE = "INDISPONIVEL"
RATE_LIMITED = "LIMITE_DE_TAXA"
AUTH_ERROR = "ERRO_DE_AUTENTICACAO"
REFUSED = "RECUSADA"
INVALID = "RESPOSTA_INVALIDA"
POLICY = "REJEITADA_POLITICA"
CIRCUIT_OPEN = "CIRCUITO_ABERTO"
ERROR = "ERRO"

FAILURE_MESSAGES = {
    TIMEOUT: "A IA demorou mais que o limite e foi interrompida.",
    UNAVAILABLE: "A API de IA está indisponível no momento.",
    RATE_LIMITED: "Limite de uso da API de IA atingido; tente novamente em instantes.",
    AUTH_ERROR: "Credencial da API de IA inválida ou ausente no servidor.",
    REFUSED: "O modelo recusou analisar este conteúdo.",
    INVALID: "A IA devolveu uma resposta fora do formato esperado.",
    POLICY: "A resposta da IA foi descartada por violar as regras de segurança do produto.",
    CIRCUIT_OPEN: "Chamadas à IA pausadas após falhas seguidas; o motor quantitativo segue normal.",
    ERROR: "Falha inesperada ao consultar a IA.",
    DISABLED: "IA desabilitada: ANTHROPIC_API_KEY não configurada no servidor.",
}


@dataclass
class AnalysisResult:
    status: str
    model: str
    prompt_version: str = PROMPT_VERSION
    explanation: SignalExplanation | None = None
    served_model: str | None = None
    stop_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    error_message: str | None = None
    warnings: list[str] = field(default_factory=list)


class AIClient:
    """`sdk` injetável nos testes; em produção é anthropic.Anthropic(api_key=<env>)."""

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
        self.model = model
        self.max_tokens = max_tokens
        self._clock = clock
        self._threshold = breaker_threshold
        self._cooldown = breaker_cooldown_s
        self._failures = 0
        self._open_until = 0.0
        if sdk is not None:
            self._sdk = sdk
        elif api_key:
            self._sdk = anthropic.Anthropic(api_key=api_key, timeout=timeout_s, max_retries=1)
        else:
            self._sdk = None

    @property
    def enabled(self) -> bool:
        return self._sdk is not None

    @property
    def breaker_open(self) -> bool:
        return self._clock() < self._open_until

    def _fail(self, status: str, started: float, exc: Exception | None = None, stop: str | None = None) -> AnalysisResult:
        if status not in (REFUSED, POLICY):  # recusa/política não indicam indisponibilidade da API
            self._failures += 1
            if self._failures >= self._threshold:
                self._open_until = self._clock() + self._cooldown
        # mensagem fixa: nunca repassa texto da exceção (poderia conter cabeçalhos/credenciais)
        return AnalysisResult(
            status=status, model=self.model, stop_reason=stop, error_message=FAILURE_MESSAGES.get(status),
            latency_ms=int((self._clock() - started) * 1000),
        )

    def analyze(self, inp: AnalysisInput) -> AnalysisResult:
        started = self._clock()
        if self._sdk is None:
            return AnalysisResult(status=DISABLED, model=self.model, error_message=FAILURE_MESSAGES[DISABLED])
        if self.breaker_open:
            return AnalysisResult(status=CIRCUIT_OPEN, model=self.model, error_message=FAILURE_MESSAGES[CIRCUIT_OPEN])
        try:
            resp = self._sdk.messages.parse(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": render_user_message(inp)}],
                output_format=SignalExplanation,
            )
        except anthropic.APITimeoutError:
            return self._fail(TIMEOUT, started)
        except anthropic.AuthenticationError:
            return self._fail(AUTH_ERROR, started)
        except anthropic.PermissionDeniedError:
            return self._fail(AUTH_ERROR, started)
        except anthropic.RateLimitError:
            return self._fail(RATE_LIMITED, started)
        except anthropic.APIConnectionError:
            return self._fail(UNAVAILABLE, started)
        except anthropic.APIStatusError as e:
            return self._fail(UNAVAILABLE if e.status_code >= 500 or e.status_code == 529 else ERROR, started)
        except ValueError:  # inclui pydantic.ValidationError (JSON fora do esquema)
            return self._fail(INVALID, started)
        except Exception:
            return self._fail(ERROR, started)

        usage = getattr(resp, "usage", None)
        in_tok, out_tok = int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)
        stop = getattr(resp, "stop_reason", None)
        latency = int((self._clock() - started) * 1000)

        def result(status: str, **kw: Any) -> AnalysisResult:
            return AnalysisResult(
                status=status, model=self.model, served_model=getattr(resp, "model", None), stop_reason=stop,
                input_tokens=in_tok, output_tokens=out_tok, latency_ms=latency,
                error_message=FAILURE_MESSAGES.get(status), **kw,
            )

        if stop == "refusal":
            return result(REFUSED)
        parsed = getattr(resp, "parsed_output", None)
        if stop == "max_tokens" or not isinstance(parsed, SignalExplanation):
            self._failures += 1
            return result(INVALID)
        verdict = check_explanation(parsed, inp)
        if not verdict.ok:
            return result(POLICY, warnings=verdict.violations)
        self._failures = 0
        return result(OK, explanation=parsed, warnings=verdict.warnings)
