import json

import httpx
import pytest
import respx

from app.core.errors import ProviderError, ProviderNotConfiguredError
from app.services.llm_service import GenerationConfig, get_provider
from tests.conftest import gemini_payload, groq_payload

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def test_missing_key_raises_configuration_error():
    with pytest.raises(ProviderNotConfiguredError) as e:
        get_provider("groq", "")
    assert "not configured" in e.value.message


def test_unknown_provider():
    with pytest.raises(ProviderError):
        get_provider("openai", "k")


@respx.mock
async def test_gemini_generate_request_and_usage():
    route = respx.post(GEMINI_URL).mock(return_value=httpx.Response(200, json=gemini_payload("Hi!", 12, 3)))
    p = get_provider("gemini", "AIzaTESTKEYTESTKEYTESTKEY")
    r = await p.generate("Say hi", "gemini-2.5-flash",
                         GenerationConfig(temperature=0.3, max_output_tokens=64, system_prompt="Be brief"))
    req = route.calls[0].request
    body = json.loads(req.content)
    assert req.headers["x-goog-api-key"] == "AIzaTESTKEYTESTKEYTESTKEY"
    assert "key=" not in str(req.url)  # key never in URL (would leak into access logs)
    assert body["generationConfig"] == {"temperature": 0.3, "maxOutputTokens": 64}
    assert body["systemInstruction"]["parts"][0]["text"] == "Be brief"
    assert (r.text, r.input_tokens, r.output_tokens, r.usage_source) == ("Hi!", 12, 3, "provider")
    assert r.latency_ms >= 0


@respx.mock
async def test_gemini_skips_thought_parts_and_handles_blocked_prompt():
    payload = gemini_payload("answer", 5, 2)
    payload["candidates"][0]["content"]["parts"].insert(0, {"text": "thinking...", "thought": True})
    respx.post(GEMINI_URL).mock(side_effect=[httpx.Response(200, json=payload),
                                             httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})])
    p = get_provider("gemini", "k" * 20)
    assert (await p.generate("q", "gemini-2.5-flash", GenerationConfig())).text == "answer"
    with pytest.raises(ProviderError, match="SAFETY"):
        await p.generate("q", "gemini-2.5-flash", GenerationConfig())


@respx.mock
async def test_groq_generate_openai_compatible():
    route = respx.post(GROQ_URL).mock(return_value=httpx.Response(200, json=groq_payload("Bonjour", 20, 4)))
    p = get_provider("groq", "gsk_" + "x" * 30)
    r = await p.generate("Translate", "llama-3.3-70b-versatile",
                         GenerationConfig(temperature=0, max_output_tokens=10, json_mode=True))
    req = route.calls[0].request
    body = json.loads(req.content)
    assert req.headers["authorization"] == "Bearer gsk_" + "x" * 30
    assert body["max_completion_tokens"] == 10 and body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}
    assert (r.text, r.input_tokens, r.output_tokens) == ("Bonjour", 20, 4)


@respx.mock
async def test_auth_error_is_mapped_and_does_not_leak_key():
    respx.post(GROQ_URL).mock(return_value=httpx.Response(401, json={"error": {"message": "Invalid API Key"}}))
    key = "gsk_SECRETSECRETSECRETSECRET"
    with pytest.raises(ProviderError) as e:
        await get_provider("groq", key).generate("x", "m", GenerationConfig())
    assert e.value.code == "provider_auth_failed"
    assert key not in e.value.message


@respx.mock
async def test_retries_on_429_then_succeeds():
    route = respx.post(GROQ_URL).mock(side_effect=[
        httpx.Response(429, headers={"retry-after": "0"}, json={"error": {"message": "slow down"}}),
        httpx.Response(200, json=groq_payload("ok", 1, 1))])
    r = await get_provider("groq", "k" * 20).generate("x", "m", GenerationConfig())
    assert r.text == "ok" and route.call_count == 2


@respx.mock
async def test_rate_limit_error_after_retries():
    respx.post(GROQ_URL).mock(return_value=httpx.Response(429, headers={"retry-after": "0"},
                                                          json={"error": {"message": "quota"}}))
    with pytest.raises(ProviderError) as e:
        await get_provider("groq", "k" * 20).generate("x", "m", GenerationConfig())
    assert e.value.code == "provider_rate_limited" and e.value.status_code == 429


@respx.mock
async def test_timeout_is_reported():
    respx.post(GEMINI_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(ProviderError) as e:
        await get_provider("gemini", "k" * 20).generate("x", "gemini-2.5-flash", GenerationConfig(timeout_s=1))
    assert e.value.code == "provider_timeout" and e.value.status_code == 504


@respx.mock
async def test_model_not_found():
    respx.post(GROQ_URL).mock(return_value=httpx.Response(404, json={"error": {"message": "model does not exist"}}))
    with pytest.raises(ProviderError) as e:
        await get_provider("groq", "k" * 20).generate("x", "nope", GenerationConfig())
    assert e.value.code == "provider_model_not_found"


@respx.mock
async def test_list_models_filters_non_chat_models():
    respx.get("https://api.groq.com/openai/v1/models").mock(return_value=httpx.Response(200, json={"data": [
        {"id": "llama-3.3-70b-versatile", "active": True}, {"id": "whisper-large-v3", "active": True},
        {"id": "old-model", "active": False}]}))
    respx.get("https://generativelanguage.googleapis.com/v1beta/models").mock(return_value=httpx.Response(
        200, json={"models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                              {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]}]}))
    assert await get_provider("groq", "k" * 20).list_models() == ["llama-3.3-70b-versatile"]
    assert await get_provider("gemini", "k" * 20).list_models() == ["gemini-2.5-flash"]
