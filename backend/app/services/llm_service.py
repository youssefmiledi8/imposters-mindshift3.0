"""LLM provider abstraction (pipeline step 6): Google Gemini and Groq.

Both providers are called over their REST APIs with httpx (no SDK lock-in):

* Gemini: POST {base}/models/{model}:generateContent, key in the `x-goog-api-key` header.
  Usage from `usageMetadata` (promptTokenCount / candidatesTokenCount / thoughtsTokenCount).
* Groq:   POST {base}/chat/completions (OpenAI-compatible), Bearer key.
  Usage from `usage` (prompt_tokens / completion_tokens).

API keys are passed per call, never logged and never included in error messages.
"""
from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfiguredError
from app.services.catalog import CATALOG

logger = logging.getLogger(__name__)


@dataclass
class GenerationConfig:
    temperature: float = 0.2
    max_output_tokens: int = 1024
    system_prompt: str | None = None
    json_mode: bool = False
    timeout_s: float | None = None


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    latency_ms: float
    finish_reason: str | None
    usage_source: str  # "provider" when the provider returned usage, else "unavailable"

    def as_dict(self) -> dict:
        return asdict(self)


class LLMProvider(ABC):
    name: str

    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None):
        if not api_key:
            raise ProviderNotConfiguredError(
                f"{CATALOG[self.name]['label']} is not configured. Add an API key in Settings "
                f"or set {self.name.upper()}_API_KEY on the server.", details={"provider": self.name})
        self._api_key = api_key
        self._client = client

    async def _post(self, url: str, *, headers: dict, payload: dict, timeout: float) -> dict:
        s = get_settings()
        client = self._client or httpx.AsyncClient(timeout=timeout)
        try:
            last_exc: Exception | None = None
            for attempt in range(s.llm_max_retries + 1):
                try:
                    r = await client.post(url, headers=headers, json=payload, timeout=timeout)
                except httpx.TimeoutException as exc:
                    last_exc = exc
                    raise ProviderError(f"{self.name} request timed out after {timeout:.0f}s",
                                        code="provider_timeout", status_code=504) from exc
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt < s.llm_max_retries:
                        await asyncio.sleep(0.5 * 2 ** attempt)
                        continue
                    raise ProviderError(f"Could not reach {self.name}: {type(exc).__name__}") from exc
                if r.status_code in (429, 500, 502, 503) and attempt < s.llm_max_retries:
                    retry_after = float(r.headers.get("retry-after", 0) or 0)
                    await asyncio.sleep(min(max(retry_after, 0.5 * 2 ** attempt), 8))
                    continue
                if r.status_code >= 400:
                    raise self._http_error(r)
                return r.json()
            raise ProviderError(f"{self.name} request failed") from last_exc
        finally:
            if self._client is None:
                await client.aclose()

    def _http_error(self, r: httpx.Response) -> ProviderError:
        try:
            body = r.json()
            err = body.get("error", body)
            msg = err.get("message") if isinstance(err, dict) else str(err)
        except Exception:
            msg = r.text[:200]
        msg = (msg or "unknown error")[:500]
        if r.status_code in (401, 403):
            return ProviderError(f"{self.name} rejected the API key ({r.status_code}): {msg}",
                                 code="provider_auth_failed", status_code=502)
        if r.status_code == 404:
            return ProviderError(f"{self.name}: model not found or not available: {msg}",
                                 code="provider_model_not_found", status_code=502)
        if r.status_code == 429:
            return ProviderError(f"{self.name} rate limit or quota exceeded: {msg}",
                                 code="provider_rate_limited", status_code=429)
        return ProviderError(f"{self.name} error {r.status_code}: {msg}")

    @abstractmethod
    async def generate(self, prompt: str, model: str, config: GenerationConfig) -> LLMResponse: ...

    @abstractmethod
    async def list_models(self) -> list[str]: ...


class GeminiProvider(LLMProvider):
    name = "gemini"

    async def generate(self, prompt: str, model: str, config: GenerationConfig) -> LLMResponse:
        s = get_settings()
        gen_cfg: dict = {"temperature": config.temperature, "maxOutputTokens": config.max_output_tokens}
        if config.json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": gen_cfg}
        if config.system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": config.system_prompt}]}
        started = time.perf_counter()
        data = await self._post(f"{s.gemini_base_url}/models/{model}:generateContent",
                                headers={"x-goog-api-key": self._api_key}, payload=payload,
                                timeout=config.timeout_s or s.llm_request_timeout_s)
        latency = (time.perf_counter() - started) * 1000
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates returned")
            raise ProviderError(f"Gemini returned no response ({reason})", code="provider_empty_response")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            text=text, provider=self.name, model=data.get("modelVersion", model),
            input_tokens=usage.get("promptTokenCount"), output_tokens=usage.get("candidatesTokenCount"),
            reasoning_tokens=usage.get("thoughtsTokenCount"), latency_ms=round(latency, 1),
            finish_reason=cand.get("finishReason"), usage_source="provider" if usage else "unavailable")

    async def list_models(self) -> list[str]:
        s = get_settings()
        client = self._client or httpx.AsyncClient(timeout=10)
        try:
            r = await client.get(f"{s.gemini_base_url}/models", headers={"x-goog-api-key": self._api_key},
                                 params={"pageSize": 200})
            r.raise_for_status()
            return sorted(m["name"].removeprefix("models/") for m in r.json().get("models", [])
                          if "generateContent" in m.get("supportedGenerationMethods", [])
                          and m["name"].startswith("models/gemini"))
        finally:
            if self._client is None:
                await client.aclose()


class GroqProvider(LLMProvider):
    name = "groq"

    async def generate(self, prompt: str, model: str, config: GenerationConfig) -> LLMResponse:
        s = get_settings()
        messages = []
        if config.system_prompt:
            messages.append({"role": "system", "content": config.system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload: dict = {"model": model, "messages": messages, "temperature": config.temperature,
                         "max_completion_tokens": config.max_output_tokens}
        if config.json_mode:
            payload["response_format"] = {"type": "json_object"}
        started = time.perf_counter()
        data = await self._post(f"{s.groq_base_url}/chat/completions",
                                headers={"Authorization": f"Bearer {self._api_key}"}, payload=payload,
                                timeout=config.timeout_s or s.llm_request_timeout_s)
        latency = (time.perf_counter() - started) * 1000
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("Groq returned no choices", code="provider_empty_response")
        usage = data.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        return LLMResponse(
            text=(choices[0].get("message") or {}).get("content") or "", provider=self.name,
            model=data.get("model", model), input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"), reasoning_tokens=details.get("reasoning_tokens"),
            latency_ms=round(latency, 1), finish_reason=choices[0].get("finish_reason"),
            usage_source="provider" if usage else "unavailable")

    async def list_models(self) -> list[str]:
        s = get_settings()
        client = self._client or httpx.AsyncClient(timeout=10)
        try:
            r = await client.get(f"{s.groq_base_url}/models", headers={"Authorization": f"Bearer {self._api_key}"})
            r.raise_for_status()
            return sorted(m["id"] for m in r.json().get("data", []) if m.get("active", True)
                          and not any(x in m["id"] for x in ("whisper", "tts", "guard", "prompt-guard")))
        finally:
            if self._client is None:
                await client.aclose()


PROVIDER_CLASSES: dict[str, type[LLMProvider]] = {"gemini": GeminiProvider, "groq": GroqProvider}


def get_provider(name: str, api_key: str, client: httpx.AsyncClient | None = None) -> LLMProvider:
    cls = PROVIDER_CLASSES.get(name)
    if cls is None:
        raise ProviderError(f"Unknown provider '{name}'", code="unknown_provider", status_code=400)
    return cls(api_key, client)
