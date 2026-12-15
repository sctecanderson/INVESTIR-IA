"""Escolhe o provedor de IA pelo ambiente. Fica fora de `app.ai` (que não pode importar a configuração)."""

from __future__ import annotations

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.budget import BudgetPolicy
from app.ai.openai_provider import OpenAIProvider
from app.ai.pricing import Overrides
from app.ai.provider import AnalysisProvider
from app.config import Settings


def make_provider(cfg: Settings) -> AnalysisProvider:
    if cfg.ai_provider == "openai":
        return OpenAIProvider(
            cfg.openai_api_key, cfg.openai_model or "", timeout_s=cfg.ai_timeout_s,
            max_tokens=cfg.openai_max_output_tokens, reasoning_effort=cfg.openai_reasoning_effort,
        )
    return AnthropicProvider(cfg.anthropic_api_key, cfg.ai_model, cfg.ai_timeout_s, cfg.ai_max_tokens)


def budget_for(cfg: Settings) -> BudgetPolicy:
    total = cfg.openai_budget_usd if cfg.ai_provider == "openai" else cfg.anthropic_budget_usd
    return BudgetPolicy(total_usd=total, daily_usd=cfg.ai_daily_budget_usd)


def price_overrides(cfg: Settings) -> Overrides:
    if cfg.openai_model and cfg.openai_price_in_per_mtok is not None and cfg.openai_price_out_per_mtok is not None:
        return {("openai", cfg.openai_model): (cfg.openai_price_in_per_mtok, cfg.openai_price_out_per_mtok)}
    return {}
