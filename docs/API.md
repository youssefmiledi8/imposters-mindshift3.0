# API reference

Base URL: `/api`. Interactive docs (Swagger UI) at `/api/docs`, ReDoc at `/api/redoc`; the full machine-readable spec is in [`openapi.json`](openapi.json).

All endpoints except `/health`, `/auth/register` and `/auth/login` need `Authorization: Bearer <token>`.

## Error format

Every error has the same shape:

```json
{ "error": { "code": "provider_not_configured", "message": "Groq is not configured. Add an API key in Settings …", "details": null } }
```

| HTTP | `code` | Meaning |
|---|---|---|
| 401 | `unauthorized` | Missing, invalid or expired token |
| 404 | `not_found` | Resource missing, or it belongs to another user |
| 409 | `email_taken` | Registration with an existing email |
| 412 | `provider_not_configured` | No API key for the selected provider (user or server) |
| 422 | `validation_error` | Invalid input. `details` lists `loc` / `msg` and never echoes the input back |
| 429 | `rate_limited` / `provider_rate_limited` | Our limiter, or the provider's quota |
| 502 | `provider_error`, `provider_auth_failed`, `provider_model_not_found`, `provider_empty_response` | Upstream LLM failure |
| 503 | `model_unavailable` | LLMLingua-2 could not load and `COMPRESSION_ALLOW_FALLBACK=false` |
| 504 | `provider_timeout` | Upstream request exceeded `LLM_REQUEST_TIMEOUT_S` |

Rate limits are per token or IP: `RATE_LIMIT_PER_MINUTE` for all endpoints, plus `RATE_LIMIT_LLM_PER_MINUTE` for model and LLM endpoints. Auth endpoints allow 10 attempts per minute per IP.

---

## Auth

### `POST /auth/register` · `POST /auth/login`
```json
{ "email": "you@example.com", "password": "at-least-8-chars" }
```
→ `{ "access_token": "…", "token_type": "bearer", "user": { "id": 1, "email": "…", "created_at": "…" } }`

### `GET /auth/me`
Returns the current user.

---

## Pipeline

### `POST /optimize`
Runs cleaning, LLMLingua-2 compression, token counting and savings estimation. It does not call the LLM.

```json
{
  "prompt": "…",
  "provider": "gemini",            // "gemini" | "groq"
  "model": "gemini-2.5-flash",
  "rate": 0.5,                     // target fraction of tokens to KEEP (0.1–0.95)
  "min_tokens_kept": 0,            // absolute floor on retained content
  "preserve_terms": ["GDPR"],      // always kept verbatim
  "preserve_constraints": true,    // constraint guard (negations, numbers, modals, identifiers)
  "preserve_entities": true,
  "remove_fillers": true,
  "save": true                     // persist to history
}
```

The response (`OptimizationOut`) contains:

| field | content |
|---|---|
| `original_prompt`, `cleaned_prompt`, `compressed_prompt` | The prompt text at each stage |
| `tokens` | `original/cleaned/compressed_tokens`, `tokens_saved`, `cleaning_saved`, `compression_saved`, `reduction_percentage`, `method` (`gemini_count_tokens`, `tiktoken:o200k_base` or `heuristic:chars/4`), `exact`, `note` |
| `compression` | `method` (`llmlingua2`, `skipped_short_prompt` or `rule_based_fallback`), `model`, target/effective/achieved rate, `guard_rescued_words`, segment counts, `protected_spans`, `duration_ms`, `warnings` |
| `cleaning` | Counts for each cleaning operation |
| `eco` | Energy (Wh, with a low–high band), water (mL), carbon (g), input and output cost saved (USD), prices used, `token_source`, `assumptions`, `is_estimate: true` |
| `diff` | Word-level segments `[{op: "equal" \| "removed" \| "added", text}]`, original → compressed |
| `timings` | `cleaning_ms`, `compression_ms`, `token_count_ms`, `total_ms` |
| `warnings` | Everything the user should know: fallback, estimate notes, guard activity |

Reduction (%) = ((Original − Compressed) / Original) × 100.

### `POST /optimize-and-run`
Takes the `/optimize` body plus:
```json
{ "temperature": 0.2, "max_output_tokens": 1024, "system_prompt": null,
  "run_baseline": true, "eval_mode": "economy" }   // "full" | "economy" | "prompt_only" | null
```
The endpoint optimizes the prompt and saves the result. It then sends the **compressed** prompt to the provider and, if `run_baseline` is set, also sends the **cleaned** prompt. Both calls run concurrently with identical settings. If `eval_mode` is set, it then evaluates quality. When both calls return provider usage, `eco` is recomputed from those exact counts (`token_source: "provider_usage"`), including output-token savings, which can be negative. The response is `OptimizationOut` with `inference` and `quality` populated. If one side fails, its error is reported in `inference.errors` and the other side is kept.

### `POST /inference`
```json
{ "provider": "groq", "model": "llama-3.3-70b-versatile", "optimization_id": 12,
  "variant": "compressed", "temperature": 0.2, "max_output_tokens": 512 }
```
`variant` is `compressed`, `cleaned` or `original`. You can send a raw `"prompt"` instead of `optimization_id`. The response includes `optimized: {text, input_tokens, output_tokens, reasoning_tokens, latency_ms, finish_reason, usage_source}`.

### `POST /evaluate`
```json
{ "optimization_id": 12, "mode": "full", "regenerate": false, "background": false,
  "temperature": 0.2, "max_output_tokens": 1024 }
```
Generates any missing baseline or optimized responses (unless `mode` is `prompt_only`), then evaluates them and saves the result. With `background: true` it returns `202 {"job_id": "…", "status": "pending"}`; poll `GET /jobs/{job_id}`.

`QualityOut` fields: `semantic_similarity`, `instruction_preservation`, `relevance`, `factual_consistency`, `completeness`, `overall_score` (all 0–1 or `null`), `verdict` (`preserved` ≥ 0.85, `minor_degradation` ≥ 0.70, `significant_degradation`, or `insufficient_data` when fewer than 2 metrics are available), `prompt_similarity`, `prompt_level_score`, `constraint_retention {score, total, missing[]}`, `sources` (where each metric came from), `judge` (reference scores, violated instructions, contradictions, summary), `missing` (metric → reason it is absent), `errors`, `disclaimer`.

| mode | extra API calls | metrics |
|---|---|---|
| `full` | 2 generations (if not stored) + 1 judge | all five |
| `economy` | 2 generations (if not stored) | semantic similarity + structural instruction preservation |
| `prompt_only` | none | prompt similarity + constraint retention |

### `POST /tokens/count`
```json
{ "texts": ["…", "…"], "provider": "gemini", "model": "gemini-2.5-flash" }
```
→ `{ "counts": [123, 80], "method": "gemini_count_tokens", "exact": true, "note": "…" }`

---

## History & analytics

### `GET /history`
Query parameters: `search` (matched against prompt text and model), `provider`, `date_from` and `date_to` (YYYY-MM-DD), `page`, `page_size` (≤ 100). Returns `{items: HistoryItem[], total, page, page_size}`.

### `GET /history/{id}`
Returns the full `OptimizationOut`, including `inference` and `quality`.

### `DELETE /history/{id}`
Returns `204`. Inference results, quality evaluations and eco metrics are deleted with the entry.

### `GET /analytics?period=day|week|month|year|all&provider=`
Returns `totals` (counts, tokens, energy with its low/high band, water, carbon, cost, number of exact token counts and of provider-usage eco rows), `timeseries` (hour, day or month buckets, zero-filled), `by_provider`, `by_model`, `quality_averages` with `quality_samples`, `recent`, and `estimates_note`. All values come from stored rows. An empty account returns zeros.

### `GET /measurements/sample?count=6`
Returns between 1 and 20 randomly selected, distinct records from the local `backend/data/measurements_clean_nodate.csv` file. The response includes the source filename, total record count, and measurements; `intelligence_index` may be `null` and `is_outlier` marks flagged rows. This sample is reference data and is not mixed into a user's prompt history or eco estimates.

---

## Settings & providers

| Method | Path | Notes |
|---|---|---|
| GET | `/settings` | `preferences` (merged with defaults), `providers` (configured?, `key_source`: `user`/`server`, masked `key_hint`, catalog models), `eco_defaults`, `pricing_as_of` |
| PATCH | `/settings` | Partial update. Unknown fields → 422. `eco` coefficients are validated (known keys, non-negative). `pricing_overrides` is replaced as a whole |
| PUT | `/settings/api-keys/{provider}` | `{"api_key": "…"}`. Stored Fernet-encrypted. The response only echoes a masked hint |
| DELETE | `/settings/api-keys/{provider}` | 204, or 404 if no key is stored |
| GET | `/providers` | Provider status and catalog |
| GET | `/providers/{provider}/models` | Live model list from the provider (also checks the key: `key_valid`). Falls back to the catalog |
| GET | `/health` | DB status, compression and embedding model status (`not_loaded`/`loading`/`ready`/`failed` with error), server keys present. `?reload_models=true` retries failed model loads |
