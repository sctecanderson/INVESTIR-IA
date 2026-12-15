"""Configuração exclusivamente por variáveis de ambiente (segredos nunca no código)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    data_max_age_s: int = 180  # idade máxima do último dado para permitir sinais
    signal_ttl_min: int = 90
    sim_autostart: bool = True  # tique automático do simulador
    sim_tick_seconds: float = 2.0
    sim_controls: bool = False  # endpoints de controle do simulador (somente desenvolvimento)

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
        )
