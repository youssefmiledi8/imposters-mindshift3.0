"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.config import get_settings

Provider = Literal["gemini", "groq"]
EvalMode = Literal["full", "economy", "prompt_only"]
_MODEL_RE = r"^[A-Za-z0-9][A-Za-z0-9._:/\-]{0,127}$"


def _check_prompt(v: str) -> str:
    if not v or not v.strip():
        raise ValueError("prompt must not be empty")
    limit = get_settings().max_prompt_chars
    if len(v) > limit:
        raise ValueError(f"prompt exceeds {limit} characters")
    return v


# --- Auth ----------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    created_at: datetime


# --- Optimization --------------------------------------------------------------------
class CompressionParams(BaseModel):
    rate: float = Field(0.5, ge=0.1, le=0.95, description="Target fraction of tokens to keep")
    min_tokens_kept: int = Field(0, ge=0, le=100_000, description="Absolute floor on retained tokens")
    preserve_terms: list[str] = Field(default_factory=list, max_length=50)
    preserve_constraints: bool = True
    preserve_entities: bool = True
    remove_fillers: bool = True

    @field_validator("preserve_terms")
    @classmethod
    def _terms(cls, v: list[str]) -> list[str]:
        return [t.strip()[:100] for t in v if t and t.strip()]


class GenerationParams(BaseModel):
    temperature: float = Field(0.2, ge=0.0, le=2.0)
    max_output_tokens: int = Field(1024, ge=1, le=32_768)
    system_prompt: str | None = Field(None, max_length=10_000)


class OptimizeRequest(CompressionParams):
    prompt: str
    provider: Provider = "gemini"
    model: str = Field("gemini-2.5-flash", pattern=_MODEL_RE)
    save: bool = True

    @field_validator("prompt")
    @classmethod
    def _validate_prompt(cls, v: str) -> str:
        return _check_prompt(v)


class OptimizeAndRunRequest(OptimizeRequest, GenerationParams):
    run_baseline: bool = True
    eval_mode: EvalMode | None = "economy"


class InferenceRequest(GenerationParams):
    provider: Provider
    model: str = Field(pattern=_MODEL_RE)
    prompt: str | None = None
    optimization_id: int | None = None
    variant: Literal["compressed", "cleaned", "original"] = "compressed"

    @field_validator("prompt")
    @classmethod
    def _p(cls, v: str | None) -> str | None:
        return None if v is None else _check_prompt(v)


class EvaluateRequest(GenerationParams):
    optimization_id: int
    mode: EvalMode = "full"
    regenerate: bool = False
    background: bool = False


class TokenCountRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=20)
    provider: Provider | None = None
    model: str | None = Field(None, pattern=_MODEL_RE)

    @field_validator("texts")
    @classmethod
    def _t(cls, v: list[str]) -> list[str]:
        limit = get_settings().max_prompt_chars
        if any(len(t) > limit for t in v):
            raise ValueError(f"text exceeds {limit} characters")
        return v


class TokenCountResponse(BaseModel):
    counts: list[int]
    method: str
    exact: bool
    note: str


class TokenStatsOut(BaseModel):
    original_tokens: int
    cleaned_tokens: int
    compressed_tokens: int
    tokens_saved: int
    cleaning_saved: int
    compression_saved: int
    reduction_percentage: float
    method: str
    exact: bool
    note: str


class LLMResponseOut(BaseModel):
    text: str
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None = None
    latency_ms: float
    finish_reason: str | None
    usage_source: str


class InferenceOut(BaseModel):
    provider: str
    model: str
    temperature: float
    max_output_tokens: int
    baseline: LLMResponseOut | None = None
    optimized: LLMResponseOut | None = None
    errors: dict[str, str] = Field(default_factory=dict)


class QualityOut(BaseModel):
    mode: str
    semantic_similarity: float | None
    instruction_preservation: float | None
    relevance: float | None
    factual_consistency: float | None
    completeness: float | None
    overall_score: float | None
    verdict: str
    prompt_similarity: float | None = None
    prompt_level_score: float | None = None
    constraint_retention: dict = Field(default_factory=dict)
    sources: dict = Field(default_factory=dict)
    judge: dict | None = None
    missing: dict = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    disclaimer: str = ""


class OptimizationOut(BaseModel):
    id: int | None
    created_at: datetime | None
    original_prompt: str
    cleaned_prompt: str
    compressed_prompt: str
    provider: str
    model: str
    tokens: TokenStatsOut
    compression: dict[str, Any]
    cleaning: dict[str, Any]
    eco: dict[str, Any]
    diff: list[dict[str, str]]
    timings: dict[str, float]
    warnings: list[str]
    inference: InferenceOut | None = None
    quality: QualityOut | None = None


class HistoryItem(BaseModel):
    id: int
    created_at: datetime
    provider: str
    model: str
    preview: str
    original_tokens: int
    compressed_tokens: int
    tokens_saved: int
    compression_percentage: float
    compression_method: str
    token_count_exact: bool
    has_inference: bool
    has_quality: bool
    overall_score: float | None
    estimated_cost_saved: float | None


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int
    page: int
    page_size: int


class JobOut(BaseModel):
    job_id: str
    status: Literal["pending", "running", "succeeded", "failed"]
    result: dict | None = None
    error: dict | None = None


# --- Settings ------------------------------------------------------------------------
class ApiKeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=512)


class PreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_provider: Provider | None = None
    default_models: dict[str, str] | None = None
    default_rate: float | None = Field(None, ge=0.1, le=0.95)
    default_temperature: float | None = Field(None, ge=0, le=2)
    default_max_output_tokens: int | None = Field(None, ge=1, le=32_768)
    default_eval_mode: EvalMode | None = None
    preserve_constraints: bool | None = None
    preserve_entities: bool | None = None
    remove_fillers: bool | None = None
    use_provider_token_count: bool | None = None
    judge_provider: Provider | None = None
    judge_model: str | None = Field(None, pattern=_MODEL_RE)
    eco: dict[str, float | bool] | None = None
    pricing_overrides: dict[str, dict[str, float]] | None = None


TokenResponse.model_rebuild()
