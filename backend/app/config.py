"""Configuração exclusivamente por variáveis de ambiente (segredos nunca no código)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation


def _opt_float(name: str) -> float | None:
    raw = os.environ.get(name)
    return float(raw) if raw not in (None, "") else None


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


def _dec(name: str, default: str = "0") -> Decimal:
    raw = os.environ.get(name, default).strip() or default
    try:
        d = Decimal(raw)
    except InvalidOperation as exc:
        raise RuntimeError(f"{name} deve ser um número") from exc
    if not d.is_finite() or d < 0:
        raise RuntimeError(f"{name} deve ser um número finito não negativo")
    return d


def _effort() -> str:
    e = os.environ.get("OPENAI_REASONING_EFFORT", "low").strip().lower()
    if e not in {"none", "low", "medium", "high", "xhigh", "max"}:
        raise RuntimeError("OPENAI_REASONING_EFFORT inválido")
    return e


def _provider() -> str:
    p = os.environ.get("AI_PROVIDER", "anthropic").strip().lower()
    if p not in {"anthropic", "openai"}:
        raise RuntimeError("AI_PROVIDER deve ser 'anthropic' ou 'openai'")
    return p


DEFAULT_OPENAI_MODEL = "gpt-6-luna"


@dataclass(frozen=True)
class Settings:
    database_url: str
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    data_max_age_s: int = 180  # idade máxima do último dado para permitir sinais
    signal_ttl_min: int = 90
    sim_autostart: bool = True  # tique automático do simulador
    sim_tick_seconds: float = 2.0
    sim_controls: bool = False  # endpoints de controle do simulador (somente desenvolvimento)
    # --- IA (Claude). A chave vem SOMENTE do ambiente e nunca aparece em repr/log/resposta. ---
    anthropic_api_key: str | None = field(default=None, repr=False)
    ai_model: str = "claude-sonnet-5-5"
    ai_timeout_s: float = 45.0
    ai_max_tokens: int = 8000
    ai_max_per_minute: int = 10  # teto de análises novas por minuto (controle de custo)
    # --- multi-provedor: anthropic é o padrão até a OpenAI ser validada em chamada real ---
    ai_provider: str = "anthropic"
    openai_api_key: str | None = field(default=None, repr=False)
    openai_model: str | None = DEFAULT_OPENAI_MODEL  # padrão aprovado: gpt-6-luna (OPENAI_MODEL sobrescreve)
    openai_max_output_tokens: int = 8000  # inclui raciocínio interno
    openai_reasoning_effort: str = "low"  # none|low|medium|high|xhigh|max (mais esforço = mais tokens = mais custo)
    openai_price_in_per_mtok: float | None = None  # sem preço configurado ⇒ nenhuma chamada é enviada
    openai_price_out_per_mtok: float | None = None
    # orçamento acumulado (US$) por fornecedor; None = sem teto. Teto diário vale para o fornecedor ativo.
    openai_budget_usd: float | None = 3.50
    anthropic_budget_usd: float | None = None
    ai_daily_budget_usd: float | None = None
    # diagnóstico de respostas rejeitadas pela política (nunca exposto pela API; purga automática)
    ai_store_rejected: bool = True
    ai_rejected_retention_days: int = 7
    # Risk Engine (etapa 8.1): padrões DEMONSTRATIVOS (incl. 6% de drawdown e 5 contratos), todos configuráveis;
    # não são recomendação nem valores de mercado
    risk_capital_brl: float = 10000.0
    risk_per_trade_pct: float = 1.0
    risk_max_daily_loss_pct: float = 3.0
    risk_stop_cooldown_min: int = 15
    risk_max_contracts: int = 5
    risk_max_drawdown_pct: float = 6.0
    risk_blocked_regimes: tuple[str, ...] = ()
    # Diário de Operações (etapa 8.2): custos PARÂMETRO (padrão 0: nenhum valor de mercado embutido)
    journal_fee_per_contract_per_side: Decimal = Decimal(0)
    journal_spread_points: Decimal = Decimal(0)
    journal_slippage_ticks: Decimal = Decimal(0)
    journal_timezone: str = "America/Sao_Paulo"
    journal_min_sample: int = 30

    @classmethod
    def from_env(cls) -> Settings:
        url = os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL não definida (veja .env.example)")
        origins = os.environ.get("CORS_ORIGINS")
        return cls(
            database_url=url,
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip())
            if origins
            else cls.cors_origins,
            data_max_age_s=int(os.environ.get("DATA_MAX_AGE_S", "180")),
            signal_ttl_min=int(os.environ.get("SIGNAL_TTL_MIN", "90")),
            sim_autostart=_bool("SIM_AUTOSTART", True),
            sim_tick_seconds=float(os.environ.get("SIM_TICK_SECONDS", "2")),
            sim_controls=_bool("SIM_CONTROLS", False),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
            ai_model=os.environ.get("AI_MODEL", "claude-sonnet-5-5"),
            ai_timeout_s=float(os.environ.get("AI_TIMEOUT_S", "45")),
            ai_max_tokens=int(os.environ.get("AI_MAX_TOKENS", "8000")),
            ai_max_per_minute=int(os.environ.get("AI_MAX_PER_MINUTE", "10")),
            ai_provider=_provider(),
            openai_api_key=os.environ.get("OPENAI_API_KEY") or None,
            openai_model=os.environ.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL,
            openai_max_output_tokens=int(os.environ.get("OPENAI_MAX_OUTPUT_TOKENS", "8000")),
            openai_reasoning_effort=_effort(),
            openai_price_in_per_mtok=_opt_float("OPENAI_PRICE_IN_PER_MTOK"),
            openai_price_out_per_mtok=_opt_float("OPENAI_PRICE_OUT_PER_MTOK"),
            openai_budget_usd=float(os.environ.get("OPENAI_BUDGET_USD", "3.50")),
            anthropic_budget_usd=_opt_float("ANTHROPIC_BUDGET_USD"),
            ai_daily_budget_usd=_opt_float("AI_DAILY_BUDGET_USD"),
            ai_store_rejected=_bool("AI_STORE_REJECTED", True),
            ai_rejected_retention_days=int(os.environ.get("AI_REJECTED_RETENTION_DAYS", "7")),
            risk_capital_brl=float(os.environ.get("RISK_CAPITAL_BRL", "10000")),
            risk_per_trade_pct=float(os.environ.get("RISK_PER_TRADE_PCT", "1")),
            risk_max_daily_loss_pct=float(os.environ.get("RISK_MAX_DAILY_LOSS_PCT", "3")),
            risk_stop_cooldown_min=int(os.environ.get("RISK_STOP_COOLDOWN_MIN", "15")),
            risk_max_contracts=int(os.environ.get("RISK_MAX_CONTRACTS", "5")),
            risk_max_drawdown_pct=float(os.environ.get("RISK_MAX_DRAWDOWN_PCT", "6")),
            risk_blocked_regimes=tuple(
                r.strip() for r in os.environ.get("RISK_BLOCKED_REGIMES", "").split(",") if r.strip()
            ),
            journal_fee_per_contract_per_side=_dec("JOURNAL_FEE_PER_CONTRACT_PER_SIDE"),
            journal_spread_points=_dec("JOURNAL_SPREAD_POINTS"),
            journal_slippage_ticks=_dec("JOURNAL_SLIPPAGE_TICKS"),
            journal_timezone=os.environ.get("JOURNAL_TIMEZONE", "America/Sao_Paulo"),
            journal_min_sample=int(os.environ.get("JOURNAL_MIN_SAMPLE", "30")),
        )
