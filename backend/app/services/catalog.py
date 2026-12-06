"""Static provider/model catalog with reference pricing.

Prices are USD per 1M tokens, taken from the providers' public pricing pages and dated
below. They change often: users can override any of them in Settings
(preferences.pricing_overrides) and the live model list is fetched from the provider API
when a key is configured. `energy_factor` scales the per-token energy coefficients by a
rough model-size class (1.0 = ~70B dense-equivalent); it is an assumption, not a measurement.
"""
from __future__ import annotations

PRICING_AS_OF = "2026-01 (reference; verify on the provider pricing page)"

CATALOG: dict[str, dict] = {
    "gemini": {
        "label": "Google Gemini",
        "default_model": "gemini-2.5-flash",
        "models": {
            "gemini-2.5-pro":        {"input": 1.25, "output": 10.00, "energy_factor": 2.0, "context": 1_048_576},
            "gemini-2.5-flash":      {"input": 0.30, "output": 2.50, "energy_factor": 0.8, "context": 1_048_576},
            "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40, "energy_factor": 0.4, "context": 1_048_576},
            "gemini-2.0-flash":      {"input": 0.10, "output": 0.40, "energy_factor": 0.6, "context": 1_048_576},
        },
    },
    "groq": {
        "label": "Groq",
        "default_model": "llama-3.3-70b-versatile",
        "models": {
            "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79, "energy_factor": 1.0, "context": 131_072},
            "llama-3.1-8b-instant":    {"input": 0.05, "output": 0.08, "energy_factor": 0.15, "context": 131_072},
            "openai/gpt-oss-120b":     {"input": 0.15, "output": 0.60, "energy_factor": 0.5, "context": 131_072},
            "openai/gpt-oss-20b":      {"input": 0.075, "output": 0.30, "energy_factor": 0.15, "context": 131_072},
            "qwen/qwen3-32b":          {"input": 0.29, "output": 0.59, "energy_factor": 0.5, "context": 131_072},
        },
    },
}

PROVIDERS = tuple(CATALOG.keys())
UNKNOWN_MODEL = {"input": None, "output": None, "energy_factor": 1.0, "context": None}


def model_info(provider: str, model: str, overrides: dict | None = None) -> dict:
    info = dict(CATALOG.get(provider, {}).get("models", {}).get(model, UNKNOWN_MODEL))
    if overrides:
        ov = overrides.get(f"{provider}/{model}") or {}
        for k in ("input", "output", "energy_factor"):
            if ov.get(k) is not None:
                info[k] = float(ov[k])
    info["known"] = model in CATALOG.get(provider, {}).get("models", {})
    return info
