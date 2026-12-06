# Environmental & economic estimation methodology

**Nothing in this module is measured.** PromptOptimizer AI cannot see the provider's hardware, data center or grid. Energy, water and carbon figures are modelled from token counts. They are useful as relative indicators ("this prompt now needs about 40 % fewer input tokens") and should not be read as absolute footprints. The UI marks every such value with an **Estimate** badge.

Method identifier stored with each record: `linear-token-coefficients-v1`, plus the token source (`estimate`, `provider_count` or `provider_usage`).

## 1. Token savings: the only input

| Source | When | Exact? |
|---|---|---|
| `provider_usage` | After `/optimize-and-run` or `/evaluate`, when the provider reported usage for both the baseline and the optimized call | Yes. These are the counts the provider bills |
| `provider_count` | Gemini `countTokens` before inference (needs a Gemini key) | Yes |
| `estimate` | tiktoken `o200k_base` (Groq, or no key), or a chars/4 heuristic if the BPE file cannot be loaded | No. Typically within ±10–20 % of the model's own tokenizer |

Output-token savings (baseline output − optimized output) exist only when both responses were generated. They can be **negative** when the compressed prompt produces a longer answer, and they are reported as negative, never hidden.

## 2. Energy

```
E_IT  = (Δin / 1000 · e_in  +  Δout / 1000 · e_out) · f_model
E     = E_IT · PUE                                     [Wh]
band  = [E · u_low, E · u_high]
```

| Parameter | Default | Rationale |
|---|---|---|
| `e_in`: Wh per 1k input tokens | 0.10 | Prefill is compute-bound and parallel, so it costs much less per token than decoding. Public analyses of large hosted models put prefill energy at roughly 0.05–0.3 Wh per 1k tokens |
| `e_out`: Wh per 1k output tokens | 0.50 | Decoding is memory-bandwidth bound. Commonly cited estimates of about 0.2–0.3 Wh for a typical chat answer of a few hundred tokens imply about 0.3–1 Wh per 1k output tokens |
| `f_model`: energy factor per model (catalog) | 0.15–2.0 | A rough size class relative to a ~70B dense-equivalent model (1.0). This is an assumption: providers do not publish parameter counts or serving efficiency for every model |
| PUE | 1.12 | Hyperscale fleet averages are about 1.08–1.2 |
| `u_low` / `u_high` | ×0.25 / ×4 | Published per-query estimates vary by more than an order of magnitude with hardware, batching, quantization and utilization |

For scale: Google's 2025 disclosure gives a median Gemini Apps text prompt as about 0.24 Wh, 0.26 mL of water and 0.03 g CO₂e. That figure includes idle capacity and overhead. The defaults above put a typical prompt-plus-answer of a few hundred tokens in that order of magnitude.

## 3. Water

```
W = E · (WUE_onsite [+ WUE_offsite])        Wh · L/kWh = mL
```

| Parameter | Default | Notes |
|---|---|---|
| `water_onsite_l_per_kwh` | 1.1 | Cooling water consumed per kWh of facility energy. Fleet values range from about 0.2 (dry or air-cooled) to about 1.8 L/kWh |
| `water_offsite_l_per_kwh` | 3.1 | Water consumed generating the electricity (scope 2). Depends strongly on the grid mix |
| `include_offsite_water` | false | Off by default so the number matches the "on-site" definition most providers report. Switch it on for a fuller footprint |

## 4. Carbon

`C = E / 1000 · carbon_g_per_kwh`. The default of **450 g CO₂e/kWh** is close to the global average grid intensity. Market-based figures for hyperscalers that buy renewables are much lower, and some regional grids are much higher. Set this to your provider region's value.

## 5. Cost

```
cost_in  = Δin  / 1e6 · price_in
cost_out = Δout / 1e6 · price_out          (only when output savings were measured)
total    = cost_in + cost_out
```

Input and output tokens are always priced separately. Reference list prices live in `backend/app/services/catalog.py` with their as-of date. Every user can override them under **Settings → Model pricing**. For a model missing from the catalog, cost is reported as `null` with a warning. No price is ever invented.

Cost does not include batch or caching discounts, free tiers or negotiated rates.

## 6. Known limitations

* The model is linear. Real energy per token depends on context length (attention cost grows with sequence length), batch size and hardware.
* Reasoning ("thinking") tokens are counted in provider usage when reported, but they are not modelled separately.
* Shorter prompts can change the response itself. Quality is evaluated separately (see the Quality Evaluation page) because token savings are worthless if the answer gets worse.
* Running LLMLingua-2 costs energy too: a small encoder pass on the server. That cost is not subtracted from the savings. For short prompts on small hosted models it can exceed them.

All coefficients are editable per user in **Settings → Environmental estimation coefficients**. Changes apply to new optimizations; stored records keep the assumptions they were computed with (`eco.assumptions`).
