"""Token counting (pipeline step 4).

Every count carries a `method` and an `exact` flag:

* ``gemini_count_tokens`` - exact, from Gemini's ``models/{model}:countTokens`` endpoint.
* ``tiktoken:<encoding>`` - estimate. tiktoken is OpenAI's BPE; Gemini (SentencePiece) and
  the open-weight models served by Groq (Llama, Qwen, GPT-OSS...) use different
  tokenizers, so counts differ by typically ±10-20 %. GPT-OSS models use o200k_harmony,
  which tiktoken's o200k_base matches closely, but that is still labelled an estimate.
* Exact Groq counts are only available *after* inference, from the response's ``usage``
  block (surfaced by llm_service as ``usage_source="provider"``).

The same method is always used for original/cleaned/compressed so the reduction
percentage is internally consistent.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from functools import lru_cache

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class TokenCount:
    tokens: int
    method: str
    exact: bool


@dataclass
class TokenStats:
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

    def as_dict(self) -> dict:
        return asdict(self)


def reduction_percentage(original: int, compressed: int) -> float:
    """Reduction (%) = ((Original - Compressed) / Original) * 100, 0 for empty input."""
    if original <= 0:
        return 0.0
    return round((original - compressed) / original * 100, 2)


_failed_encodings: set[str] = set()


@lru_cache(maxsize=4)
def _encoding(name: str):
    import tiktoken

    return tiktoken.get_encoding(name)


def count_tiktoken(text: str, encoding: str | None = None) -> TokenCount:
    """tiktoken count. If the BPE file cannot be loaded (offline, no TIKTOKEN_CACHE_DIR), a
    chars/4 heuristic is used and labelled as such; the failure is cached to avoid retrying."""
    enc_name = encoding or get_settings().tiktoken_encoding
    if enc_name not in _failed_encodings:
        try:
            n = len(_encoding(enc_name).encode(text, disallowed_special=()))
            return TokenCount(n, f"tiktoken:{enc_name}", False)
        except Exception as exc:  # offline without cached BPE files, unknown encoding...
            _failed_encodings.add(enc_name)
            logger.warning("tiktoken encoding %s unavailable (%s); using character heuristic",
                           enc_name, type(exc).__name__)
    return TokenCount(max(1, round(len(text) / 4)) if text else 0, "heuristic:chars/4", False)


async def count_gemini(texts: list[str], model: str, api_key: str, client: httpx.AsyncClient | None = None
                       ) -> list[int]:
    s = get_settings()
    url = f"{s.gemini_base_url}/models/{model}:countTokens"
    own = client is None
    client = client or httpx.AsyncClient(timeout=15)
    try:
        results = []
        for text in texts:
            if not text:
                results.append(0)
                continue
            r = await client.post(url, headers={"x-goog-api-key": api_key},
                                  json={"contents": [{"role": "user", "parts": [{"text": text}]}]})
            r.raise_for_status()
            results.append(int(r.json()["totalTokens"]))
        return results
    finally:
        if own:
            await client.aclose()


async def count_many(texts: list[str], provider: str | None = None, model: str | None = None,
                     api_key: str | None = None) -> tuple[list[int], str, bool, str]:
    """Count several texts with one consistent method. Returns (counts, method, exact, note)."""
    s = get_settings()
    if provider == "gemini" and api_key and model and s.use_provider_token_count:
        try:
            counts = await count_gemini(texts, model, api_key)
            return counts, "gemini_count_tokens", True, "Exact counts from the Gemini countTokens API."
        except Exception as exc:
            logger.warning("Gemini countTokens failed (%s); falling back to tiktoken", type(exc).__name__)
            note = "Gemini countTokens failed; tiktoken estimate used instead."
        else:  # pragma: no cover
            note = ""
    elif provider == "groq":
        note = ("Groq exposes no pre-inference token-count endpoint; tiktoken estimate shown. "
                "Exact usage is reported after inference.")
    elif provider == "gemini":
        note = "No Gemini API key configured; tiktoken estimate shown."
    else:
        note = "tiktoken estimate."
    results = [count_tiktoken(t) for t in texts]
    method = results[0].method if results else "tiktoken"
    if method.startswith("heuristic"):
        note = (note.replace("tiktoken estimate", "character-based estimate")
                + " tiktoken BPE files could not be loaded (set TIKTOKEN_CACHE_DIR or allow network).")
    return [r.tokens for r in results], method, False, note


async def compute_stats(original: str, cleaned: str, compressed: str, provider: str | None = None,
                        model: str | None = None, api_key: str | None = None) -> TokenStats:
    (o, c, z), method, exact, note = await count_many([original, cleaned, compressed], provider, model, api_key)
    return TokenStats(
        original_tokens=o, cleaned_tokens=c, compressed_tokens=z, tokens_saved=max(0, o - z),
        cleaning_saved=o - c, compression_saved=c - z, reduction_percentage=reduction_percentage(o, z),
        method=method, exact=exact, note=note,
    )
