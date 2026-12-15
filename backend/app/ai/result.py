"""Resultado e status de uma análise, independentes do fornecedor."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.ai.prompt import PROMPT_VERSION
from app.ai.schemas import SignalExplanation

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
NO_FUNDS = "SALDO_INSUFICIENTE"  # o fornecedor recusou por falta de saldo/cota
BUDGET = "ORCAMENTO_ESGOTADO"  # barrado localmente: a chamada nem saiu
UNKNOWN_COST = "CUSTO_DESCONHECIDO"  # barrado localmente: sem preço configurado para o modelo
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
    NO_FUNDS: "O fornecedor de IA informou saldo ou cota insuficiente; nenhuma análise foi feita.",
    BUDGET: "Orçamento de IA atingido; a chamada não foi enviada. O motor quantitativo segue normal.",
    UNKNOWN_COST: "Preço do modelo não configurado; por segurança a chamada não foi enviada.",
    ERROR: "Falha inesperada ao consultar a IA.",
    DISABLED: "IA desabilitada: chave do provedor não configurada no servidor.",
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
    provider: str = "anthropic"
    usage_raw: dict[str, Any] = field(default_factory=dict)  # uso exatamente como a API devolveu
    # Só diagnóstico: resposta barrada pela política. NUNCA é exibida; o serviço a guarda com prazo de retenção.
    rejected: SignalExplanation | None = None
    violation_details: list[dict[str, str]] = field(default_factory=list)
