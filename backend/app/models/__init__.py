"""SQLAlchemy ORM models."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    settings: Mapped["UserSettings | None"] = relationship(back_populates="user", uselist=False,
                                                           cascade="all, delete-orphan")
    credentials: Mapped[list["ProviderCredential"]] = relationship(back_populates="user",
                                                                   cascade="all, delete-orphan")


class OptimizationHistory(Base):
    __tablename__ = "optimization_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    original_prompt: Mapped[str] = mapped_column(Text)
    cleaned_prompt: Mapped[str] = mapped_column(Text)
    compressed_prompt: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str] = mapped_column(String(128))
    original_tokens: Mapped[int] = mapped_column(Integer)
    cleaned_tokens: Mapped[int] = mapped_column(Integer, default=0)
    compressed_tokens: Mapped[int] = mapped_column(Integer)
    tokens_saved: Mapped[int] = mapped_column(Integer)
    compression_percentage: Mapped[float] = mapped_column(Float)
    token_count_method: Mapped[str] = mapped_column(String(64), default="tiktoken")
    token_count_exact: Mapped[bool] = mapped_column(Boolean, default=False)
    compression_method: Mapped[str] = mapped_column(String(64), default="llmlingua2")
    target_rate: Mapped[float] = mapped_column(Float, default=0.5)
    processing_time_ms: Mapped[float] = mapped_column(Float, default=0.0)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    inference: Mapped["InferenceResult | None"] = relationship(back_populates="optimization", uselist=False,
                                                              cascade="all, delete-orphan")
    quality: Mapped["QualityEvaluation | None"] = relationship(back_populates="optimization", uselist=False,
                                                              cascade="all, delete-orphan")
    eco: Mapped["EcoMetric | None"] = relationship(back_populates="optimization", uselist=False,
                                                  cascade="all, delete-orphan")


class InferenceResult(Base):
    __tablename__ = "inference_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    optimization_id: Mapped[int] = mapped_column(ForeignKey("optimization_history.id", ondelete="CASCADE"),
                                                 unique=True, index=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    temperature: Mapped[float] = mapped_column(Float, default=0.0)
    max_output_tokens: Mapped[int] = mapped_column(Integer, default=1024)
    baseline_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    optimized_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    # input_tokens / output_tokens / latency describe the optimized (compressed) run.
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency: Mapped[float | None] = mapped_column(Float, nullable=True)  # milliseconds
    baseline_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baseline_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baseline_latency: Mapped[float | None] = mapped_column(Float, nullable=True)
    usage_source: Mapped[str] = mapped_column(String(32), default="provider")
    errors: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    optimization: Mapped[OptimizationHistory] = relationship(back_populates="inference")


class QualityEvaluation(Base):
    __tablename__ = "quality_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    optimization_id: Mapped[int] = mapped_column(ForeignKey("optimization_history.id", ondelete="CASCADE"),
                                                 unique=True, index=True)
    semantic_similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    instruction_preservation: Mapped[float | None] = mapped_column(Float, nullable=True)
    relevance: Mapped[float | None] = mapped_column(Float, nullable=True)
    factual_consistency: Mapped[float | None] = mapped_column(Float, nullable=True)
    completeness: Mapped[float | None] = mapped_column(Float, nullable=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    verdict: Mapped[str] = mapped_column(String(64), default="insufficient_data")
    mode: Mapped[str] = mapped_column(String(32), default="full")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    optimization: Mapped[OptimizationHistory] = relationship(back_populates="quality")


class EcoMetric(Base):
    __tablename__ = "eco_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    optimization_id: Mapped[int] = mapped_column(ForeignKey("optimization_history.id", ondelete="CASCADE"),
                                                 unique=True, index=True)
    estimated_energy_saved: Mapped[float] = mapped_column(Float)  # Wh
    estimated_water_saved: Mapped[float] = mapped_column(Float)   # mL
    estimated_cost_saved: Mapped[float] = mapped_column(Float)    # USD
    estimated_carbon_saved: Mapped[float] = mapped_column(Float, default=0.0)  # gCO2e
    estimation_method: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    optimization: Mapped[OptimizationHistory] = relationship(back_populates="eco")


class ProviderCredential(Base):
    """User-supplied provider API key, encrypted at rest with Fernet. Never returned in clear."""
    __tablename__ = "provider_credentials"
    __table_args__ = (UniqueConstraint("user_id", "provider", name="uq_credential_user_provider"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    encrypted_key: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="credentials")


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="settings")
