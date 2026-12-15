"""Modelo relacional. Prices em NUMERIC; estados/modos protegidos por CHECK constraints."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

SYMBOLS = ("WIN", "WDO")
STATUSES = ("WATCHING", "BUY", "SELL", "INVALIDATED", "EXPIRED")
DIRECTIONS = ("COMPRA", "VENDA", "NEUTRO")
MODES = ("SIMULATED", "DELAYED", "REALTIME")
QUALITIES = ("DEMO", "VALIDATED", "UNVERIFIED")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class DataSnapshot(Base):
    """Origem, modo, qualidade e timestamp de cada leitura de dados que embasou algo."""

    __tablename__ = "data_snapshots"
    __table_args__ = (
        UniqueConstraint("symbol", "source", "mode", "as_of", name="uq_snapshot_identity"),
        CheckConstraint(_in("symbol", SYMBOLS), name="ck_snapshot_symbol"),
        CheckConstraint(_in("mode", MODES), name="ck_snapshot_mode"),
        CheckConstraint(_in("quality", QUALITIES), name="ck_snapshot_quality"),
        CheckConstraint("length(source) > 0", name="ck_snapshot_source"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(12))
    quality: Mapped[str] = mapped_column(String(12))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    validation_issues: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        CheckConstraint(_in("symbol", SYMBOLS), name="ck_signal_symbol"),
        CheckConstraint(_in("status", STATUSES), name="ck_signal_status"),
        CheckConstraint(_in("direction", DIRECTIONS), name="ck_signal_direction"),
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_signal_score"),
        CheckConstraint("calibration IN ('NAO_CALIBRADO','CALIBRADO')", name="ck_signal_calib"),
        Index("ix_signals_symbol_issued", "symbol", "issued_at"),
        Index("ix_signals_status", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32),
        Computed("'SIM-' || symbol || '-' || lpad(id::text, 5, '0')", persisted=True),
        unique=True,
    )
    dedupe_key: Mapped[str] = mapped_column(String(120), unique=True)  # símbolo|estratégia|sessão
    symbol: Mapped[str] = mapped_column(String(8))
    strategy: Mapped[str] = mapped_column(String(80))
    strategy_version: Mapped[str] = mapped_column(String(20))
    model_version: Mapped[str] = mapped_column(String(40))
    direction: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reference_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    stop: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    targets: Mapped[list[float]] = mapped_column(JSONB)
    risk_reward: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    confirmation: Mapped[list[str]] = mapped_column(JSONB)
    invalidation: Mapped[list[str]] = mapped_column(JSONB)
    score: Mapped[int] = mapped_column(SmallInteger)
    calibration: Mapped[str] = mapped_column(String(14), default="NAO_CALIBRADO")
    regime: Mapped[str] = mapped_column(String(20))
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("data_snapshots.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    snapshot: Mapped[DataSnapshot] = relationship(lazy="joined")
    changes: Mapped[list[SignalStateChange]] = relationship(
        back_populates="signal", order_by="SignalStateChange.id", lazy="selectin"
    )


class SignalStateChange(Base):
    """Trilha de auditoria append-only (trigger no banco impede UPDATE/DELETE)."""

    __tablename__ = "signal_state_changes"
    __table_args__ = (
        CheckConstraint(_in("to_status", STATUSES), name="ck_change_to"),
        CheckConstraint("from_status IS NULL OR " + _in("from_status", STATUSES), name="ck_change_from"),
        Index("ix_changes_signal", "signal_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"))
    from_status: Mapped[str | None] = mapped_column(String(12), nullable=True)
    to_status: Mapped[str] = mapped_column(String(12))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # tempo dos dados
    note: Mapped[str] = mapped_column(Text)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("data_snapshots.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    signal: Mapped[Signal] = relationship(back_populates="changes")


class SignalBlock(Base):
    """Registro de tentativas de gerar sinal bloqueadas por dados inválidos/desatualizados."""

    __tablename__ = "signal_blocks"
    __table_args__ = (
        CheckConstraint(_in("symbol", SYMBOLS), name="ck_block_symbol"),
        Index("ix_blocks_symbol_at", "symbol", "recorded_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(8))
    reasons: Mapped[list[Any]] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(12))
    quality: Mapped[str] = mapped_column(String(12))
    data_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # relógio dos dados
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, default=1)


class AiAnalysis(Base):
    """Registro imutável de cada consulta à IA: modelo, versão do prompt, entrada, resultado e custo."""

    __tablename__ = "ai_analyses"
    __table_args__ = (
        Index("ix_ai_signal_requested", "signal_id", "requested_at"),
        Index("ix_ai_input_hash", "signal_id", "provider", "input_hash", "prompt_version", "model"),
        Index("ix_ai_provider_model", "provider", "model", "requested_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"))
    status: Mapped[str] = mapped_column(String(24))
    provider: Mapped[str] = mapped_column(String(16), default="anthropic", server_default="anthropic")
    model: Mapped[str] = mapped_column(String(60))  # modelo solicitado
    served_model: Mapped[str | None] = mapped_column(String(80), nullable=True)  # modelo que respondeu
    prompt_version: Mapped[str] = mapped_column(String(24))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    input_hash: Mapped[str] = mapped_column(String(64))
    input_json: Mapped[dict[str, Any]] = mapped_column(JSONB)  # exatamente o que o modelo recebeu
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    warnings: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    stop_reason: Mapped[str | None] = mapped_column(String(24), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    usage_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)  # uso como a API devolveu
    price_in_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)  # preço usado no cálculo
    price_out_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AiRejectedOutput(Base):
    """Resposta da IA barrada pela política, guardada SÓ para diagnóstico e por prazo limitado.

    Nunca é exposta pela API. O trigger proíbe UPDATE e só permite DELETE depois de `expires_at`
    (retenção). `ai_analyses` continua estritamente append-only.
    """

    __tablename__ = "ai_rejected_outputs"
    __table_args__ = (Index("ix_ai_rejected_expires", "expires_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("ai_analyses.id"), unique=True)
    stored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_json: Mapped[dict[str, Any]] = mapped_column(JSONB)  # explicação rejeitada, já saneada
    violations: Mapped[list[Any]] = mapped_column(JSONB)  # regra + trecho que disparou
