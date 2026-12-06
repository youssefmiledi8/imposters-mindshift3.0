"""Economic & environmental savings estimator (pipeline step 5).

NOTHING here is measured. Energy, water and carbon are *estimates* derived from token
counts with linear, configurable coefficients. See docs/ECO_METHODOLOGY.md for sources
and the reasoning behind the defaults. Key assumptions:

* Energy scales linearly with tokens processed. Input (prefill) tokens are much cheaper
  than output (decode) tokens, hence separate coefficients.
* Coefficients describe IT (accelerator + host) energy for a ~70B dense-equivalent model;
  `energy_factor` from the catalog scales them per model, and PUE adds facility overhead.
* Water = facility energy × on-site WUE (cooling), optionally + off-site water intensity
  of electricity generation.
* Carbon = facility energy × grid carbon intensity.
* The uncertainty band (low/high multipliers) is wide on purpose: published per-query
  estimates span more than an order of magnitude.

Cost savings use the provider's list prices (input and output priced separately); token
counts for cost are exact whenever provider-reported usage is available.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.services.catalog import PRICING_AS_OF, model_info

METHOD_VERSION = "linear-token-coefficients-v1"


@dataclass
class EcoCoefficients:
    energy_wh_per_1k_input_tokens: float = 0.10
    energy_wh_per_1k_output_tokens: float = 0.50
    pue: float = 1.12
    water_onsite_l_per_kwh: float = 1.1
    water_offsite_l_per_kwh: float = 3.1
    include_offsite_water: bool = False
    carbon_g_per_kwh: float = 450.0
    uncertainty_low: float = 0.25
    uncertainty_high: float = 4.0

    @classmethod
    def from_prefs(cls, prefs: dict | None) -> "EcoCoefficients":
        base = cls()
        for k, v in (prefs or {}).items():
            if hasattr(base, k) and v is not None:
                setattr(base, k, type(getattr(base, k))(v))
        return base

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class EcoEstimate:
    input_tokens_saved: int
    output_tokens_saved: int | None
    token_source: str
    energy_wh: float
    energy_wh_low: float
    energy_wh_high: float
    water_ml: float
    carbon_g: float
    input_cost_saved_usd: float | None
    output_cost_saved_usd: float | None
    cost_saved_usd: float | None
    price_input_per_m: float | None
    price_output_per_m: float | None
    pricing_as_of: str
    estimation_method: str = METHOD_VERSION
    is_estimate: bool = True
    assumptions: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def estimate_savings(*, provider: str, model: str, input_tokens_saved: int,
                     output_tokens_saved: int | None = None, token_source: str = "estimate",
                     coefficients: EcoCoefficients | None = None, pricing_overrides: dict | None = None
                     ) -> EcoEstimate:
    c = coefficients or EcoCoefficients()
    info = model_info(provider, model, pricing_overrides)
    warnings: list[str] = []
    factor = info["energy_factor"]
    if not info["known"]:
        warnings.append(f"Model '{model}' not in catalog: energy factor 1.0 assumed and no pricing "
                        "unless configured in Settings.")

    out_saved = output_tokens_saved or 0
    it_energy = (input_tokens_saved / 1000 * c.energy_wh_per_1k_input_tokens
                 + out_saved / 1000 * c.energy_wh_per_1k_output_tokens) * factor
    energy = it_energy * c.pue
    water_l_per_kwh = c.water_onsite_l_per_kwh + (c.water_offsite_l_per_kwh if c.include_offsite_water else 0)
    water_ml = energy * water_l_per_kwh  # Wh * L/kWh == mL
    carbon = energy / 1000 * c.carbon_g_per_kwh

    price_in, price_out = info["input"], info["output"]
    in_cost = round(input_tokens_saved / 1e6 * price_in, 8) if price_in is not None else None
    out_cost = None
    if output_tokens_saved is not None and price_out is not None:
        out_cost = round(output_tokens_saved / 1e6 * price_out, 8)
    if price_in is None:
        warnings.append("No pricing for this model; cost savings not computed.")
    total = None if in_cost is None else round(in_cost + (out_cost or 0.0), 8)
    if output_tokens_saved is not None and output_tokens_saved < 0:
        warnings.append("The optimized prompt produced a longer response than the baseline; "
                        "output-side savings are negative.")

    return EcoEstimate(
        input_tokens_saved=input_tokens_saved, output_tokens_saved=output_tokens_saved,
        token_source=token_source, energy_wh=round(energy, 6),
        energy_wh_low=round(energy * c.uncertainty_low, 6), energy_wh_high=round(energy * c.uncertainty_high, 6),
        water_ml=round(water_ml, 6), carbon_g=round(carbon, 6),
        input_cost_saved_usd=in_cost, output_cost_saved_usd=out_cost, cost_saved_usd=total,
        price_input_per_m=price_in, price_output_per_m=price_out, pricing_as_of=PRICING_AS_OF,
        assumptions={**c.as_dict(), "energy_factor": factor, "water_l_per_kwh_applied": water_l_per_kwh},
        warnings=warnings,
    )
