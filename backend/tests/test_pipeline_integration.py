"""End-to-end pipeline tests: HTTP API -> cleaning -> compression -> tokens -> eco ->
provider calls (mocked at HTTP level) -> quality evaluation -> persistence -> analytics."""
import asyncio
import json

import httpx
import respx

from tests.conftest import LONG_PROMPT, gemini_payload, groq_payload

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_GEN = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
GEMINI_COUNT = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:countTokens"

BASELINE = '{"summary": "Revenue grew 12.5% in Q3 2024 driven by CustomerPortal.", "risks": ["supply chain"]}'
OPTIMIZED = '{"summary": "Q3 2024 revenue grew 12.5%, helped by the CustomerPortal launch.", "risks": ["supply chain"]}'
JUDGE = json.dumps({"reference": {"instruction_following": 9, "relevance": 9, "completeness": 9},
                    "candidate": {"instruction_following": 9, "relevance": 9, "completeness": 8},
                    "factual_consistency": 10, "violated_instructions": [], "contradictions": [],
                    "summary": "Equivalent content."})


def _groq_router(prompt_tokens_by_kind):
    """Respond per request type: judge (json_mode + system prompt), baseline (longer prompt) or optimized."""
    def handler(request: httpx.Request):
        body = json.loads(request.content)
        if body.get("response_format") and body["messages"][0]["role"] == "system":
            return httpx.Response(200, json=groq_payload(JUDGE, 900, 120))
        prompt = body["messages"][-1]["content"]
        if "really" in prompt or len(prompt) > 500:  # cleaned (baseline) prompt is longer
            return httpx.Response(200, json=groq_payload(BASELINE, prompt_tokens_by_kind["baseline"], 40))
        return httpx.Response(200, json=groq_payload(OPTIMIZED, prompt_tokens_by_kind["optimized"], 38))
    return handler


@respx.mock
def test_full_pipeline_groq(auth_client):
    auth_client.put("/api/settings/api-keys/groq", json={"api_key": "gsk_" + "t" * 32})
    route = respx.post(GROQ_URL).mock(side_effect=_groq_router({"baseline": 160, "optimized": 95}))
    r = auth_client.post("/api/optimize-and-run", json={
        "prompt": LONG_PROMPT, "provider": "groq", "model": "llama-3.3-70b-versatile", "rate": 0.5,
        "temperature": 0.1, "max_output_tokens": 300, "run_baseline": True, "eval_mode": "full"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert route.call_count == 3  # baseline + optimized + judge

    # identical settings for both generations
    gen_bodies = [json.loads(c.request.content) for c in route.calls if "response_format" not in
                  json.loads(c.request.content)]
    assert len(gen_bodies) == 2
    assert {b["temperature"] for b in gen_bodies} == {0.1}
    assert {b["max_completion_tokens"] for b in gen_bodies} == {300}
    sent = {b["messages"][-1]["content"] for b in gen_bodies}
    assert sent == {d["cleaned_prompt"], d["compressed_prompt"]}

    inf = d["inference"]
    assert inf["baseline"]["text"] == BASELINE and inf["optimized"]["text"] == OPTIMIZED
    assert inf["baseline"]["input_tokens"] == 160 and inf["optimized"]["input_tokens"] == 95

    # eco recomputed from provider-reported usage (exact tokens, estimated impact)
    eco = d["eco"]
    assert eco["token_source"] == "provider_usage"
    assert eco["input_tokens_saved"] == 65 and eco["output_tokens_saved"] == 2
    assert eco["is_estimate"] is True

    q = d["quality"]
    assert q["mode"] == "full"
    assert q["factual_consistency"] == 1.0 and q["relevance"] == 0.9
    assert q["semantic_similarity"] is not None and q["overall_score"] is not None
    assert q["verdict"] in ("preserved", "minor_degradation")

    # persisted & visible in history / analytics
    detail = auth_client.get(f"/api/history/{d['id']}").json()
    assert detail["inference"]["optimized"]["text"] == OPTIMIZED
    assert detail["quality"]["overall_score"] == q["overall_score"]
    item = auth_client.get("/api/history").json()["items"][0]
    assert item["has_inference"] and item["has_quality"]
    a = auth_client.get("/api/analytics").json()
    assert a["totals"]["with_quality"] == 1 and a["totals"]["provider_usage_eco"] == 1
    assert a["quality_averages"]["overall_score"] == q["overall_score"]


@respx.mock
def test_full_pipeline_gemini_exact_counts_economy_mode(auth_client):
    auth_client.put("/api/settings/api-keys/gemini", json={"api_key": "AIza" + "g" * 35})
    counts = iter([180, 170, 90])
    respx.post(GEMINI_COUNT).mock(side_effect=lambda req: httpx.Response(200, json={"totalTokens": next(counts)}))

    def gen(request):
        text = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        if len(text) > 500:
            return httpx.Response(200, json=gemini_payload(BASELINE, 171, 40))
        return httpx.Response(200, json=gemini_payload(OPTIMIZED, 91, 41))

    gen_route = respx.post(GEMINI_GEN).mock(side_effect=gen)
    d = auth_client.post("/api/optimize-and-run", json={
        "prompt": LONG_PROMPT, "provider": "gemini", "model": "gemini-2.5-flash", "eval_mode": "economy"}).json()
    assert d["tokens"]["exact"] is True and d["tokens"]["method"] == "gemini_count_tokens"
    assert d["tokens"]["original_tokens"] == 180 and d["tokens"]["reduction_percentage"] == 50.0
    assert gen_route.call_count == 2  # economy mode: no judge call
    assert d["eco"]["output_tokens_saved"] == -1 and d["eco"]["output_cost_saved_usd"] < 0
    assert d["quality"]["relevance"] is None and "economy" in d["quality"]["missing"]["relevance"]


def test_optimize_and_run_without_provider_key_is_a_clear_error(auth_client):
    r = auth_client.post("/api/optimize-and-run", json={"prompt": LONG_PROMPT, "provider": "groq",
                                                        "model": "llama-3.3-70b-versatile"})
    assert r.status_code == 412
    assert r.json()["error"]["code"] == "provider_not_configured"
    assert auth_client.get("/api/history").json()["total"] == 0  # no half-finished record


@respx.mock
def test_provider_failure_on_one_side_is_reported(auth_client):
    auth_client.put("/api/settings/api-keys/groq", json={"api_key": "gsk_" + "t" * 32})

    def handler(request):
        prompt = json.loads(request.content)["messages"][-1]["content"]
        if len(prompt) > 500:
            return httpx.Response(500, json={"error": {"message": "boom"}})
        return httpx.Response(200, json=groq_payload(OPTIMIZED, 90, 30))

    respx.post(GROQ_URL).mock(side_effect=handler)
    d = auth_client.post("/api/optimize-and-run", json={
        "prompt": LONG_PROMPT, "provider": "groq", "model": "llama-3.3-70b-versatile", "eval_mode": "full"}).json()
    assert d["inference"]["baseline"] is None and "baseline" in d["inference"]["errors"]
    assert d["inference"]["optimized"]["text"] == OPTIMIZED
    q = d["quality"]
    assert q["verdict"] == "insufficient_data"
    assert "Missing reference response(s): baseline" in q["missing"]["semantic_similarity"]
    assert d["eco"]["token_source"] == "estimate"  # no provider usage for baseline -> keep estimate


@respx.mock
def test_inference_endpoint_variants(auth_client):
    auth_client.put("/api/settings/api-keys/groq", json={"api_key": "gsk_" + "t" * 32})
    route = respx.post(GROQ_URL).mock(return_value=httpx.Response(200, json=groq_payload("answer", 10, 2)))
    opt = auth_client.post("/api/optimize", json={"prompt": LONG_PROMPT, "provider": "groq",
                                                  "model": "llama-3.3-70b-versatile"}).json()
    r = auth_client.post("/api/inference", json={"provider": "groq", "model": "llama-3.3-70b-versatile",
                                                 "optimization_id": opt["id"], "variant": "compressed"})
    assert r.status_code == 200 and r.json()["optimized"]["text"] == "answer"
    assert json.loads(route.calls[0].request.content)["messages"][-1]["content"] == opt["compressed_prompt"]
    r = auth_client.post("/api/inference", json={"provider": "groq", "model": "llama-3.3-70b-versatile",
                                                 "prompt": "Say hi"})
    assert r.json()["optimized"]["input_tokens"] == 10
    assert auth_client.post("/api/inference", json={"provider": "groq", "model": "m"}).status_code == 422


@respx.mock
def test_evaluate_existing_optimization_and_background_job(auth_client):
    auth_client.put("/api/settings/api-keys/groq", json={"api_key": "gsk_" + "t" * 32})
    route = respx.post(GROQ_URL).mock(side_effect=_groq_router({"baseline": 150, "optimized": 90}))
    opt_id = auth_client.post("/api/optimize", json={"prompt": LONG_PROMPT, "provider": "groq",
                                                     "model": "llama-3.3-70b-versatile"}).json()["id"]
    # prompt_only: zero API calls
    q = auth_client.post("/api/evaluate", json={"optimization_id": opt_id, "mode": "prompt_only"}).json()
    assert route.call_count == 0 and q["prompt_level_score"] is not None
    # economy: generates the two missing responses
    q = auth_client.post("/api/evaluate", json={"optimization_id": opt_id, "mode": "economy"}).json()
    assert route.call_count == 2 and q["semantic_similarity"] is not None
    # full: reuses stored responses, adds only the judge call
    q = auth_client.post("/api/evaluate", json={"optimization_id": opt_id, "mode": "full"}).json()
    assert route.call_count == 3 and q["relevance"] == 0.9

    r = auth_client.post("/api/evaluate", json={"optimization_id": opt_id, "mode": "full", "background": True})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    for _ in range(50):
        j = auth_client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("succeeded", "failed"):
            break
        asyncio.run(asyncio.sleep(0.02))
    assert j["status"] == "succeeded", j
    assert j["result"]["mode"] == "full"
    assert auth_client.get("/api/jobs/unknown").status_code == 404
    assert auth_client.post("/api/evaluate", json={"optimization_id": 999, "mode": "full"}).status_code == 404
