from datetime import date, timedelta

import httpx
import respx

from app.core.rate_limit import limiter
from tests.conftest import LONG_PROMPT

GROQ_MODELS = "https://api.groq.com/openai/v1/models"


def _opt(c, **kw):
    body = {"prompt": LONG_PROMPT, "provider": "groq", "model": "llama-3.3-70b-versatile", "rate": 0.5, **kw}
    return c.post("/api/optimize", json=body)


# --- health & errors ------------------------------------------------------------------
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    d = r.json()
    assert d["database"]["ok"] is True
    assert d["compression_model"]["status"] == "ready"
    assert d["providers_server_configured"] == {"gemini": False, "groq": False}


def test_error_format_and_auth_required(client):
    r = client.post("/api/optimize", json={"prompt": "x"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/nope").json()["error"]["code"] == "not_found"


def test_validation_errors_do_not_echo_input(auth_client):
    r = auth_client.post("/api/optimize", json={"prompt": "   ", "provider": "groq", "model": "m"})
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "validation_error"
    assert "input" not in str(body["error"]["details"][0])
    r = auth_client.post("/api/optimize", json={"prompt": "hi", "provider": "openai", "model": "m"})
    assert r.status_code == 422
    r = auth_client.post("/api/optimize", json={"prompt": "hi", "provider": "groq", "model": "m", "rate": 2})
    assert r.status_code == 422


# --- auth ------------------------------------------------------------------------------
def test_register_login_me(client):
    r = client.post("/api/auth/register", json={"email": "A@Example.com", "password": "longpassword"})
    assert r.status_code == 201
    assert client.post("/api/auth/register", json={"email": "a@example.com", "password": "longpassword"}
                       ).json()["error"]["code"] == "email_taken"
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-pass"}).status_code == 401
    tok = client.post("/api/auth/login", json={"email": "a@example.com", "password": "longpassword"}
                      ).json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
    assert me["email"] == "a@example.com" and "password_hash" not in me
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_short_password_rejected(client):
    assert client.post("/api/auth/register", json={"email": "b@example.com", "password": "short"}).status_code == 422


# --- optimize & tokens ----------------------------------------------------------------
def test_optimize_returns_full_breakdown(auth_client):
    r = _opt(auth_client)
    assert r.status_code == 200, r.text
    d = r.json()
    t = d["tokens"]
    assert d["id"] is not None
    assert t["original_tokens"] > t["cleaned_tokens"] > t["compressed_tokens"] > 0
    assert t["tokens_saved"] == t["original_tokens"] - t["compressed_tokens"]
    assert t["reduction_percentage"] == round((t["original_tokens"] - t["compressed_tokens"])
                                              / t["original_tokens"] * 100, 2)
    assert t["exact"] is False  # groq pre-inference counts are estimates
    assert d["compression"]["method"] == "llmlingua2"
    assert d["eco"]["is_estimate"] is True and d["eco"]["energy_wh"] > 0
    assert d["eco"]["cost_saved_usd"] > 0
    assert any(s["op"] == "removed" for s in d["diff"])
    assert set(d["timings"]) >= {"cleaning_ms", "compression_ms", "token_count_ms", "total_ms"}


def test_optimize_without_saving(auth_client):
    d = _opt(auth_client, save=False).json()
    assert d["id"] is None
    assert auth_client.get("/api/history").json()["total"] == 0


def test_prompt_size_limit(auth_client):
    r = _opt(auth_client, prompt="x" * 100_001)
    assert r.status_code == 422


def test_token_count_endpoint(auth_client):
    r = auth_client.post("/api/tokens/count", json={"texts": ["Hello world", "a b c d"], "provider": "groq"})
    d = r.json()
    assert d["counts"] == [2, 4] and d["exact"] is False and "Groq" in d["note"]


# --- history ---------------------------------------------------------------------------
def test_history_crud_search_and_filters(auth_client):
    a = _opt(auth_client).json()["id"]
    b = _opt(auth_client, prompt=LONG_PROMPT.replace("quarterly", "annual"), provider="gemini",
             model="gemini-2.5-flash").json()["id"]
    page = auth_client.get("/api/history").json()
    assert page["total"] == 2 and page["items"][0]["id"] == b
    assert auth_client.get("/api/history", params={"provider": "gemini"}).json()["total"] == 1
    assert auth_client.get("/api/history", params={"search": "annual"}).json()["items"][0]["id"] == b
    assert auth_client.get("/api/history", params={"search": "100%_"}).json()["total"] == 0
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert auth_client.get("/api/history", params={"date_from": tomorrow}).json()["total"] == 0
    assert auth_client.get("/api/history", params={"date_to": tomorrow}).json()["total"] == 2
    detail = auth_client.get(f"/api/history/{a}").json()
    assert detail["original_prompt"] == LONG_PROMPT and detail["diff"] and detail["eco"]["energy_wh"] > 0
    assert auth_client.delete(f"/api/history/{a}").status_code == 204
    assert auth_client.get(f"/api/history/{a}").status_code == 404
    assert auth_client.get("/api/history").json()["total"] == 1


def test_history_is_isolated_between_users(auth_client, client):
    item = _opt(auth_client).json()["id"]
    other = client.post("/api/auth/register", json={"email": "other@example.com", "password": "password-123"})
    h = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.get(f"/api/history/{item}", headers=h).status_code == 404
    assert client.delete(f"/api/history/{item}", headers=h).status_code == 404
    assert client.get("/api/history", headers=h).json()["total"] == 0


# --- analytics -------------------------------------------------------------------------
def test_analytics_empty_is_zero_not_fabricated(auth_client):
    d = auth_client.get("/api/analytics", params={"period": "week"}).json()
    assert d["totals"]["prompts_optimized"] == 0 and d["totals"]["tokens_saved"] == 0
    assert len(d["timeseries"]) in (7, 8) and all(p["prompts"] == 0 for p in d["timeseries"])
    assert d["recent"] == []


def test_analytics_aggregates(auth_client):
    r1, r2 = _opt(auth_client).json(), _opt(auth_client).json()
    d = auth_client.get("/api/analytics", params={"period": "month"}).json()
    t = d["totals"]
    assert t["prompts_optimized"] == 2
    assert t["tokens_saved"] == r1["tokens"]["tokens_saved"] + r2["tokens"]["tokens_saved"]
    assert abs(t["energy_wh"] - (r1["eco"]["energy_wh"] + r2["eco"]["energy_wh"])) < 1e-9
    assert sum(p["prompts"] for p in d["timeseries"]) == 2
    assert d["by_provider"][0]["provider"] == "groq"
    assert len(d["recent"]) == 2 and "not measured" in d["estimates_note"]
    assert auth_client.get("/api/analytics", params={"period": "decade"}).status_code == 422
    for p in ("day", "year", "all"):
        assert auth_client.get("/api/analytics", params={"period": p}).status_code == 200


# --- settings & API keys -------------------------------------------------------------
def test_api_keys_are_encrypted_and_never_returned(auth_client):
    from app.db.session import SessionLocal
    from app.models import ProviderCredential

    key = "gsk_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    r = auth_client.put("/api/settings/api-keys/groq", json={"api_key": key})
    assert r.status_code == 200 and key not in r.text and r.json()["key_hint"].endswith("3456")
    s = auth_client.get("/api/settings").json()
    assert key not in str(s)
    groq = next(p for p in s["providers"] if p["provider"] == "groq")
    assert groq["configured"] and groq["key_source"] == "user"
    with SessionLocal() as db:
        stored = db.query(ProviderCredential).one().encrypted_key
    assert key not in stored
    assert auth_client.delete("/api/settings/api-keys/groq").status_code == 204
    assert auth_client.delete("/api/settings/api-keys/groq").status_code == 404


def test_preferences_patch_and_validation(auth_client):
    r = auth_client.patch("/api/settings", json={"default_rate": 0.35, "eco": {"pue": 1.3}})
    p = r.json()["preferences"]
    assert p["default_rate"] == 0.35 and p["eco"]["pue"] == 1.3 and p["eco"]["energy_wh_per_1k_input_tokens"] > 0
    assert auth_client.patch("/api/settings", json={"eco": {"bogus": 1}}).status_code == 422
    assert auth_client.patch("/api/settings", json={"eco": {"pue": -1}}).status_code == 422
    assert auth_client.patch("/api/settings", json={"not_a_field": 1}).status_code == 422
    # eco coefficients are applied to new optimizations
    d = _opt(auth_client).json()
    assert d["eco"]["assumptions"]["pue"] == 1.3


@respx.mock
def test_live_model_listing(auth_client):
    assert auth_client.get("/api/providers/groq/models").json()["source"] == "catalog"
    auth_client.put("/api/settings/api-keys/groq", json={"api_key": "gsk_" + "k" * 30})
    respx.get(GROQ_MODELS).mock(return_value=httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}]}))
    d = auth_client.get("/api/providers/groq/models").json()
    assert d == {"provider": "groq", "source": "provider_api", "models": ["llama-3.3-70b-versatile"],
                 "key_valid": True}
    respx.get(GROQ_MODELS).mock(return_value=httpx.Response(401, json={}))
    assert auth_client.get("/api/providers/groq/models").json()["key_valid"] is False


# --- rate limiting --------------------------------------------------------------------
def test_rate_limit(auth_client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_llm_per_minute", 2)
    limiter.reset()
    codes = [_opt(auth_client, save=False).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    r = _opt(auth_client, save=False)
    assert r.json()["error"]["code"] == "rate_limited"


def test_settings_parse_comma_separated_cors(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("CORS_ORIGINS", "http://a.com, http://b.com")
    assert Settings().cors_origins == ["http://a.com", "http://b.com"]


def test_production_requires_secrets(monkeypatch):
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET", "change-me")
    with pytest.raises(ValidationError):
        Settings()
