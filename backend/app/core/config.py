"""Application configuration loaded from environment variables (.env)."""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Application -------------------------------------------------------
    app_name: str = "PromptOptimizer AI"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api"
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:5173", "http://localhost:8080"])

    # --- Security ----------------------------------------------------------
    # Secret used to sign JWT access tokens. MUST be overridden in production.
    jwt_secret: str = Field(default="change-me-in-production-please-32+chars")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 12
    # Fernet key (urlsafe base64, 32 bytes) used to encrypt user-supplied provider API keys at rest.
    # If empty, a key is derived from jwt_secret (acceptable for development only).
    encryption_key: str = ""
    rate_limit_per_minute: int = 60
    rate_limit_llm_per_minute: int = 20
    max_prompt_chars: int = 100_000

    # --- Database ----------------------------------------------------------
    database_url: str = "postgresql+psycopg://promptopt:promptopt@localhost:5432/promptopt"
    db_auto_create: bool = False  # create tables without Alembic (tests / quick start only)

    # --- LLM providers (server-level fallbacks; users can store their own keys) ---
    gemini_api_key: str = ""
    groq_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    llm_request_timeout_s: float = 60.0
    llm_max_retries: int = 2

    # --- Compression (LLMLingua-2) ----------------------------------------
    llmlingua_model: str = "microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank"
    llmlingua_device: str = "cpu"
    llmlingua_preload: bool = True  # warm the model in a background thread at startup
    compression_min_tokens: int = 24  # prompts shorter than this are not compressed
    compression_chunk_max_words: int = 350  # long prompts are compressed chunk by chunk
    # When the model cannot be loaded, fall back to rule-based cleaning only (explicitly flagged)
    # instead of returning an error.
    compression_allow_fallback: bool = True

    # --- Quality evaluation -------------------------------------------------
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_preload: bool = False

    # --- Tokenization -------------------------------------------------------
    tiktoken_encoding: str = "o200k_base"
    use_provider_token_count: bool = True  # call Gemini countTokens when a key is configured

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v):  # allow comma-separated env var
        if isinstance(v, str):
            if v.strip().startswith("["):
                import json

                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _production_secrets(self):
        if self.environment == "production":
            if self.jwt_secret.startswith("change-me") or len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be set to a random value of 32+ characters in production")
            if not self.encryption_key:
                raise ValueError("ENCRYPTION_KEY must be set in production (Fernet key)")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
