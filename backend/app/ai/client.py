"""Compatibilidade: `AIClient` é o provedor Anthropic; status e mensagens vivem em `app.ai.result`."""

from __future__ import annotations

from app.ai.anthropic_provider import AnthropicProvider as AIClient
from app.ai.result import *
from app.ai.result import AnalysisResult

__all__ = ["AIClient", "AnalysisResult"]
