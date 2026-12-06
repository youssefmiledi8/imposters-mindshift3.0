"""Test fixtures.

The suite runs without API keys, GPUs or network access:
* LLM providers are mocked at the HTTP layer with respx (real request/response shapes).
* LLMLingua-2 is replaced by `FakeLingua`, which mimics its extractive behaviour (drops the
  lowest-information words until the target rate is met) and its `compress_prompt` API.
* Sentence-Transformers is replaced by a deterministic bag-of-words embedder.
* tiktoken's BPE is replaced by a deterministic word/punctuation tokenizer, so counts are
  stable whether or not the BPE file can be downloaded.

Set TEST_DATABASE_URL to run against PostgreSQL instead of in-memory SQLite.
Tests marked `model` / `live` use real weights / real APIs and are skipped by default.
"""
from __future__ import annotations

import hashlib
import os
import re

os.environ.setdefault("ENVIRONMENT", "test")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:")
os.environ["LLMLINGUA_PRELOAD"] = "false"
os.environ["EMBEDDING_PRELOAD"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["RATE_LIMIT_LLM_PER_MINUTE"] = "1000"
os.environ["LLM_MAX_RETRIES"] = "1"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-123"

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.rate_limit import limiter  # noqa: E402
from app.db.session import Base, engine  # noqa: E402
from app.services import token_service  # noqa: E402
from app.services.compression_service import model_manager  # noqa: E402
from app.services.quality_service import embedding_manager  # noqa: E402

STOPWORDS = {"the", "a", "an", "of", "to", "and", "is", "are", "that", "this", "in", "for", "on", "with", "as",
             "be", "it", "by", "at", "from", "or", "which", "was", "were", "very", "really", "some", "so",
             "please", "also", "then", "there", "their", "into", "about", "would", "could", "can", "will",
             "i", "you", "we", "they", "my", "your", "our", "has", "have", "had", "do", "does", "not", "no",
             "never", "must", "only"}


class FakeLingua:
    """Mimics llmlingua.PromptCompressor(use_llmlingua2=True).compress_prompt for list contexts.

    Note: it deliberately drops negations/modals (they are in STOPWORDS) so that the
    constraint guard has something to rescue - a real model sometimes does this too.
    """

    def __init__(self):
        self.calls: list[dict] = []

    def compress_prompt(self, context, rate=0.5, force_tokens=(), force_reserve_digit=False, **kw):
        self.calls.append({"n": len(context), "rate": rate, "force_tokens": list(force_tokens),
                           "force_reserve_digit": force_reserve_digit, **kw})
        out = []
        for text in context:
            words = re.findall(r"\w+|[^\w\s]", text)
            n_keep = max(1, int(round(len(words) * rate)))
            scored = []
            for i, w in enumerate(words):
                score = 0.1 if w.lower() in STOPWORDS else (0.05 if w in force_tokens else 0.5 + len(w) / 100)
                if force_reserve_digit and any(c.isdigit() for c in w):
                    score = 1.0
                scored.append((score, -i, i))
            keep = sorted(i for _, _, i in sorted(scored, reverse=True)[:n_keep])
            out.append(" ".join(words[i] for i in keep))
        return {"compressed_prompt": "\n\n".join(out), "compressed_prompt_list": out}


class FakeEmbedder:
    def encode(self, sentences, normalize_embeddings=True, **kw):
        vecs = []
        for s in sentences:
            v = np.zeros(256)
            for w in re.findall(r"\w+", s.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1
            n = np.linalg.norm(v)
            vecs.append(v / n if n and normalize_embeddings else v)
        return np.array(vecs)


class FakeEncoding:
    def encode(self, text, disallowed_special=()):
        return re.findall(r"\w+|[^\w\s]", text)


@pytest.fixture(autouse=True)
def _fakes(monkeypatch):
    fake = FakeLingua()
    model_manager.set_backend(fake, "fake-llmlingua-2")
    embedding_manager.set_backend(FakeEmbedder(), "fake-embedder")
    monkeypatch.setattr(token_service, "_encoding", lambda name: FakeEncoding())
    token_service._failed_encodings.clear()
    limiter.reset()
    yield fake
    model_manager.set_backend(None)
    embedding_manager.set_backend(None)


@pytest.fixture()
def fake_lingua(_fakes):
    return _fakes


@pytest.fixture()
def db_tables():
    import app.models  # noqa: F401

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture()
def client(db_tables):
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth_client(client):
    r = client.post("/api/auth/register", json={"email": "user@example.com", "password": "correct-horse-1"})
    assert r.status_code == 201, r.text
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return client


LONG_PROMPT = (
    "Hello there! I was wondering if you could please write a detailed summary of the following quarterly "
    "report for the board of directors.   The summary must be under 200 words and must not mention the "
    "names of individual employees. Focus on the revenue growth of 12.5% in Q3 2024, the new CustomerPortal "
    "launch, and the risks related to the supply_chain module. Do not include any speculative forecasts. "
    "Format the answer as a JSON object with the keys `summary` and `risks`.\n\n\n"
    "The report explains that the company has really really grown its customer base across the European "
    "and Asian markets, and that the operating margin has improved because of the efficiency programme that "
    "was introduced at the beginning of the year. Thank you so much!"
)


def gemini_payload(text: str, prompt_tokens: int, out_tokens: int) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": prompt_tokens, "candidatesTokenCount": out_tokens,
                              "totalTokenCount": prompt_tokens + out_tokens},
            "modelVersion": "gemini-2.5-flash"}


def groq_payload(text: str, prompt_tokens: int, out_tokens: int, model="llama-3.3-70b-versatile") -> dict:
    return {"id": "chatcmpl-1", "object": "chat.completion", "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": out_tokens,
                      "total_tokens": prompt_tokens + out_tokens}}
