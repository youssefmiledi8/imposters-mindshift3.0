import os

import pytest

from app.core.errors import ModelUnavailableError
from app.services import compression_service as cs
from app.services.cleaning_service import clean_prompt
from app.services.compression_service import CompressionOptions, compress, model_manager
from tests.conftest import LONG_PROMPT


def _cleaned():
    return clean_prompt(LONG_PROMPT).cleaned


def test_compresses_with_llmlingua_interface(fake_lingua):
    r = compress(_cleaned(), CompressionOptions(rate=0.5))
    assert r.method == "llmlingua2"
    assert r.words_after < r.words_before
    call = fake_lingua.calls[0]
    assert call["rate"] == 0.5
    assert call["use_context_level_filter"] is False
    assert call["force_tokens"] == cs.PUNCT_FORCE_TOKENS  # only punctuation is forced
    assert call["force_reserve_digit"] is True


def test_compression_is_extractive_not_truncation():
    cleaned = _cleaned()
    r = compress(cleaned, CompressionOptions(rate=0.4))
    # Content from the END of the prompt survives -> not a prefix truncation.
    assert "programme" in r.compressed or "efficiency" in r.compressed
    words = cleaned.split()
    assert r.compressed.split() != words[: len(r.compressed.split())]


def test_constraint_guard_restores_negations_numbers_entities_and_terms():
    r = compress(_cleaned(), CompressionOptions(rate=0.3, preserve_terms=["board of directors"]))
    c = r.compressed
    for token in ("not", "must", "200", "12.5%", "Q3", "2024", "CustomerPortal", "supply_chain", "JSON",
                  "board", "directors"):
        assert token in c, token
    assert r.guard_rescued  # the fake model drops 'not'/'must'; the guard put them back
    assert "Constraint guard" in " ".join(r.warnings)


def test_guard_can_be_disabled():
    a = compress(_cleaned(), CompressionOptions(rate=0.3, preserve_constraints=False, preserve_entities=False))
    b = compress(_cleaned(), CompressionOptions(rate=0.3))
    assert a.words_after < b.words_after


def test_lower_rate_compresses_more():
    lo = compress(_cleaned(), CompressionOptions(rate=0.3, preserve_constraints=False))
    hi = compress(_cleaned(), CompressionOptions(rate=0.8, preserve_constraints=False))
    assert lo.words_after < hi.words_after


def test_min_tokens_kept_raises_effective_rate(fake_lingua):
    r = compress(_cleaned(), CompressionOptions(rate=0.2, min_tokens_kept=100_000))
    assert r.effective_rate == 1.0
    assert fake_lingua.calls[0]["rate"] == 1.0


def test_code_and_urls_are_never_sent_to_the_model(fake_lingua):
    prompt = ("Please review the following implementation carefully and explain every bug that you can find "
              "in it, with references to the documentation at https://docs.python.org/3/library/re.html\n"
              "```python\ndef add(a, b):\n    return a - b\n```\nThen suggest a corrected version of the code.")
    r = compress(prompt, CompressionOptions(rate=0.4))
    assert "```python\ndef add(a, b):\n    return a - b\n```" in r.compressed
    assert "https://docs.python.org/3/library/re.html" in r.compressed
    assert r.protected_spans >= 2


def test_preserves_line_structure():
    prompt = ("Write a cover letter for a senior data engineer position at a fintech company.\n"
              "Mention experience with Spark, Airflow and dbt across several large migration projects.\n"
              "Keep the tone professional and the letter under 300 words in total length.")
    r = compress(prompt, CompressionOptions(rate=0.5))
    assert r.compressed.count("\n") == 2


def test_short_prompts_are_skipped(fake_lingua):
    r = compress("Translate 'hello' to French.")
    assert r.method == "skipped_short_prompt"
    assert r.compressed == "Translate 'hello' to French."
    assert fake_lingua.calls == []


def test_long_prompts_are_chunked(fake_lingua):
    sentence = "The migration plan describes how each regional database cluster is moved to the new platform. "
    r = compress(sentence * 120, CompressionOptions(rate=0.5))
    assert r.method == "llmlingua2"
    assert fake_lingua.calls[0]["n"] > 1  # one long line split into several model chunks


def test_fallback_is_explicit_when_model_unavailable(monkeypatch):
    model_manager.set_backend(None)
    monkeypatch.setattr(model_manager, "get", lambda: (_ for _ in ()).throw(ModelUnavailableError("no weights")))
    cleaned = _cleaned()
    r = compress(cleaned, CompressionOptions(allow_fallback=True))
    assert r.method == "rule_based_fallback"
    assert r.compressed == cleaned  # no truncation substitute
    assert "LLMLingua-2 unavailable" in r.warnings[0]
    with pytest.raises(ModelUnavailableError):
        compress(cleaned, CompressionOptions(allow_fallback=False))


def test_model_manager_reports_load_failure(monkeypatch):
    import builtins

    mm = cs.ModelManager()
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name == "llmlingua":
            raise ImportError("no llmlingua", name="llmlingua")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ModelUnavailableError):
        mm.get()
    assert mm.info()["status"] == "failed" and "llmlingua" in mm.info()["error"]
    mm.retry()
    assert mm.status == "not_loaded"


@pytest.mark.model
@pytest.mark.skipif(not os.environ.get("RUN_MODEL_TESTS"), reason="set RUN_MODEL_TESTS=1 (downloads weights)")
def test_real_llmlingua2_model():
    model_manager.set_backend(None)
    mm = cs.ModelManager()
    backend = mm.get()
    model_manager.set_backend(backend, mm.model_name)
    r = compress(_cleaned(), CompressionOptions(rate=0.5))
    assert r.method == "llmlingua2"
    assert r.words_after < r.words_before
    assert "not" in r.compressed and "200" in r.compressed
