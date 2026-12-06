import httpx
import pytest
import respx

from app.services import token_service
from app.services.eco_service import EcoCoefficients, estimate_savings
from app.services.token_service import compute_stats, count_tiktoken, reduction_percentage

GEMINI_COUNT = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:countTokens"


# --- Token counting -------------------------------------------------------------------
def test_reduction_percentage_formula():
    assert reduction_percentage(200, 120) == 40.0
    assert reduction_percentage(3, 2) == 33.33
    assert reduction_percentage(0, 0) == 0.0
    assert reduction_percentage(100, 100) == 0.0


def test_tiktoken_count_is_labelled_as_estimate():
    c = count_tiktoken("Hello, world!")
    assert c.tokens == 4 and c.exact is False and c.method.startswith("tiktoken:")


def test_heuristic_fallback_when_bpe_unavailable(monkeypatch):
    def boom(name):
        raise OSError("offline")

    monkeypatch.setattr(token_service, "_encoding", boom)
    c = count_tiktoken("x" * 40)
    assert c.method == "heuristic:chars/4" and c.tokens == 10 and not c.exact
    assert count_tiktoken("").tokens == 0


async def test_compute_stats_consistent_breakdown():
    s = await compute_stats("a  b c d e f g h", "a b c d e f g h", "a c e g")
    assert (s.original_tokens, s.cleaned_tokens, s.compressed_tokens) == (8, 8, 4)
    assert s.tokens_saved == 4 and s.reduction_percentage == 50.0
    assert s.cleaning_saved + s.compression_saved == s.tokens_saved
    assert not s.exact


async def test_groq_counts_are_estimates_with_note():
    s = await compute_stats("one two three", "one two three", "one three", provider="groq", model="x", api_key="k")
    assert not s.exact and "Groq" in s.note


@respx.mock
async def test_gemini_count_tokens_is_exact():
    route = respx.post(GEMINI_COUNT).mock(side_effect=[httpx.Response(200, json={"totalTokens": n})
                                                       for n in (50, 45, 20)])
    s = await compute_stats("orig", "clean", "comp", provider="gemini", model="gemini-2.5-flash",
                            api_key="AIzaFAKEFAKEFAKEFAKEFAKE")
    assert route.call_count == 3
    assert route.calls[0].request.headers["x-goog-api-key"] == "AIzaFAKEFAKEFAKEFAKEFAKE"
    assert (s.original_tokens, s.compressed_tokens, s.reduction_percentage) == (50, 20, 60.0)
    assert s.exact and s.method == "gemini_count_tokens"


@respx.mock
async def test_gemini_count_failure_falls_back_to_estimate():
    respx.post(GEMINI_COUNT).mock(return_value=httpx.Response(403, json={"error": {"message": "bad key"}}))
    s = await compute_stats("a b c", "a b c", "a c", provider="gemini", model="gemini-2.5-flash", api_key="k")
    assert not s.exact and "failed" in s.note


# --- Eco & cost -----------------------------------------------------------------------
def test_eco_estimate_math_is_linear_and_documented():
    c = EcoCoefficients(energy_wh_per_1k_input_tokens=0.1, energy_wh_per_1k_output_tokens=0.5, pue=1.0,
                        water_onsite_l_per_kwh=2.0, include_offsite_water=False, carbon_g_per_kwh=500)
    e = estimate_savings(provider="groq", model="llama-3.3-70b-versatile", input_tokens_saved=10_000,
                         coefficients=c)
    assert e.energy_wh == pytest.approx(1.0)          # 10k * 0.1/1k * factor 1.0 * PUE 1.0
    assert e.water_ml == pytest.approx(2.0)           # 1 Wh * 2 L/kWh = 2 mL
    assert e.carbon_g == pytest.approx(0.5)           # 0.001 kWh * 500 g
    assert e.energy_wh_low < e.energy_wh < e.energy_wh_high
    assert e.is_estimate and e.estimation_method == "linear-token-coefficients-v1"
    assert e.cost_saved_usd == pytest.approx(10_000 / 1e6 * 0.59)


def test_input_and_output_pricing_are_separate():
    e = estimate_savings(provider="gemini", model="gemini-2.5-flash", input_tokens_saved=1_000_000,
                         output_tokens_saved=100_000, token_source="provider_usage")
    assert e.input_cost_saved_usd == pytest.approx(0.30)
    assert e.output_cost_saved_usd == pytest.approx(0.25)
    assert e.cost_saved_usd == pytest.approx(0.55)
    assert e.token_source == "provider_usage"


def test_negative_output_savings_are_reported_not_hidden():
    e = estimate_savings(provider="gemini", model="gemini-2.5-flash", input_tokens_saved=100,
                         output_tokens_saved=-50)
    assert e.output_cost_saved_usd < 0
    assert any("longer response" in w for w in e.warnings)


def test_offsite_water_and_pricing_overrides():
    base = estimate_savings(provider="groq", model="llama-3.1-8b-instant", input_tokens_saved=1000)
    wet = estimate_savings(provider="groq", model="llama-3.1-8b-instant", input_tokens_saved=1000,
                           coefficients=EcoCoefficients(include_offsite_water=True))
    assert wet.water_ml > base.water_ml
    ov = estimate_savings(provider="groq", model="llama-3.1-8b-instant", input_tokens_saved=1_000_000,
                          pricing_overrides={"groq/llama-3.1-8b-instant": {"input": 1.0}})
    assert ov.input_cost_saved_usd == pytest.approx(1.0)


def test_unknown_model_has_no_fabricated_price():
    e = estimate_savings(provider="groq", model="some-new-model", input_tokens_saved=1000)
    assert e.cost_saved_usd is None
    assert any("not in catalog" in w for w in e.warnings)


def test_coefficients_from_prefs():
    c = EcoCoefficients.from_prefs({"pue": 1.5, "unknown": 3})
    assert c.pue == 1.5
