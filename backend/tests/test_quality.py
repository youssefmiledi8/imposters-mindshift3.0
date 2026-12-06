import json

import pytest

from app.core.errors import ProviderError
from app.services import quality_service as qs
from app.services.llm_service import LLMResponse

PROMPT = "List 3 benefits of unit testing. Do not mention cost. Answer in JSON with key `benefits`."
BASE = '{"benefits": ["catches regressions early", "documents behaviour", "enables safe refactoring"]}'
OPT = '{"benefits": ["catches regressions early", "documents expected behaviour", "makes refactoring safe"]}'


class FakeJudge:
    name = "groq"

    def __init__(self, payload=None, fail=False):
        self.payload = payload
        self.fail = fail
        self.prompts = []

    async def generate(self, prompt, model, config):
        self.prompts.append((prompt, config))
        if self.fail:
            raise ProviderError("judge down")
        text = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        return LLMResponse(text, "groq", model, 100, 50, None, 10.0, "stop", "provider")


JUDGE_OK = {"reference": {"instruction_following": 10, "relevance": 9, "completeness": 9},
            "candidate": {"instruction_following": 9, "relevance": 9, "completeness": 8},
            "factual_consistency": 10, "violated_instructions": [], "contradictions": [], "summary": "Equivalent."}


def test_constraint_extraction_and_retention():
    items = qs.extract_constraints(PROMPT)
    types = {i["type"] for i in items}
    assert {"number", "negation", "constraint", "technical"} <= types or {"number", "negation", "constraint"} <= types
    full = qs.constraint_retention(PROMPT, PROMPT)
    assert full["score"] == 1.0 and full["missing"] == []
    lossy = qs.constraint_retention(PROMPT, "List benefits unit testing. mention cost. Answer JSON `benefits`.")
    assert lossy["score"] < 1.0
    assert any(m["type"] == "negation" for m in lossy["missing"])
    assert any(m["value"] == "3" for m in lossy["missing"])


def test_semantic_similarity_bounds():
    assert qs.cosine_similarity("same text here", "same text here") == pytest.approx(1.0)
    assert qs.cosine_similarity("alpha beta", "gamma delta") < 0.5
    assert qs.cosine_similarity("", "x") is None


async def test_full_mode_with_llm_judge():
    judge = FakeJudge(JUDGE_OK)
    r = await qs.evaluate(mode="full", cleaned_prompt=PROMPT, compressed_prompt=PROMPT, baseline_response=BASE,
                          optimized_response=OPT, judge=judge, judge_model="llama-3.3-70b-versatile")
    assert r.instruction_preservation == 0.9 and r.relevance == 0.9 and r.completeness == 0.8
    assert r.factual_consistency == 1.0
    assert 0 < r.semantic_similarity <= 1
    assert r.overall_score is not None and r.verdict in {"preserved", "minor_degradation"}
    assert r.sources["relevance"].startswith("llm_judge")
    assert r.missing == {}
    prompt, cfg = judge.prompts[0]
    assert cfg.temperature == 0.0 and cfg.json_mode
    assert BASE in prompt and OPT in prompt and PROMPT in prompt
    assert "not establish factual correctness" in r.disclaimer


async def test_judge_json_in_code_fence_and_clamping():
    payload = "```json\n" + json.dumps({**JUDGE_OK, "factual_consistency": 14}) + "\n```"
    r = await qs.evaluate(mode="full", cleaned_prompt=PROMPT, compressed_prompt=PROMPT, baseline_response=BASE,
                          optimized_response=OPT, judge=FakeJudge(payload), judge_model="m")
    assert r.factual_consistency == 1.0


async def test_economy_mode_skips_judge_and_reports_missing():
    judge = FakeJudge(JUDGE_OK)
    r = await qs.evaluate(mode="economy", cleaned_prompt=PROMPT, compressed_prompt=PROMPT, baseline_response=BASE,
                          optimized_response=OPT, judge=judge, judge_model="m")
    assert judge.prompts == []
    assert r.semantic_similarity is not None
    assert r.sources["instruction_preservation"] == "structural_constraint_retention"
    assert "economy" in r.missing["relevance"]
    assert r.overall_score is not None  # similarity + structural


async def test_prompt_only_mode_needs_no_responses():
    r = await qs.evaluate(mode="prompt_only", cleaned_prompt=PROMPT, compressed_prompt=PROMPT,
                          baseline_response=None, optimized_response=None)
    assert r.semantic_similarity is None and "prompt_only" in r.missing["semantic_similarity"]
    assert r.prompt_similarity == pytest.approx(1.0)
    assert r.prompt_level_score == pytest.approx(1.0)
    assert r.verdict == "insufficient_data"


async def test_missing_reference_response_is_explicit():
    r = await qs.evaluate(mode="full", cleaned_prompt=PROMPT, compressed_prompt=PROMPT, baseline_response=None,
                          optimized_response=OPT, judge=FakeJudge(JUDGE_OK), judge_model="m",
                          generation_errors={"baseline": "groq rate limit"})
    assert "Missing reference response(s): baseline" in r.missing["semantic_similarity"]
    assert any("baseline generation failed" in e for e in r.errors)
    assert r.verdict == "insufficient_data"


async def test_judge_failure_is_reported_not_faked():
    r = await qs.evaluate(mode="full", cleaned_prompt=PROMPT, compressed_prompt=PROMPT, baseline_response=BASE,
                          optimized_response=OPT, judge=FakeJudge(fail=True), judge_model="m")
    assert r.relevance is None and r.missing["relevance"] == "LLM judge failed"
    assert any("judge failed" in e for e in r.errors)


async def test_embedding_unavailable_is_reported():
    qs.embedding_manager.set_backend(None)
    qs.embedding_manager.status, qs.embedding_manager.error = "failed", "no weights"
    r = await qs.evaluate(mode="economy", cleaned_prompt=PROMPT, compressed_prompt=PROMPT, baseline_response=BASE,
                          optimized_response=OPT)
    assert r.semantic_similarity is None
    assert "no weights" in r.missing["semantic_similarity"]


def test_overall_weighting_and_verdicts():
    r = qs.QualityReport(mode="full", semantic_similarity=1.0, instruction_preservation=1.0, relevance=1.0,
                         factual_consistency=1.0, completeness=1.0)
    assert qs._overall(r) == (1.0, "preserved")
    r.instruction_preservation = 0.0
    score, verdict = qs._overall(r)
    assert score == pytest.approx(0.7) and verdict == "minor_degradation"
    r.factual_consistency = 0.0
    assert qs._overall(r)[1] == "significant_degradation"


def test_invalid_mode():
    import asyncio

    with pytest.raises(ValueError):
        asyncio.run(qs.evaluate(mode="cheap", cleaned_prompt="a", compressed_prompt="a", baseline_response=None,
                                optimized_response=None))
