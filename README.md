# PromptOptimizer AI

A web platform for compressing LLM prompts. Before a prompt is sent to Google Gemini or Groq, it is cleaned with rules and then compressed with **LLMLingua-2**. Every step is measured: tokens before and after, API cost, estimated energy and water. The compressed prompt is then checked against the original: both are sent to the same model with the same settings, and the two answers are compared for meaning, instruction-following, relevance, factual consistency and completeness.

The numbers come from real runs. Dashboards are computed from stored results. When a provider or model is not available, the UI says so instead of showing made-up output.

```
prompt ─► rule-based cleaning ─► LLMLingua-2 (+ constraint guard) ─► token counting ─► cost/eco estimate
                                                                                              │
                     ┌──────────── same model, same settings ─────────────┐                   │
   cleaned prompt ─► │ baseline response                                   │                   ▼
compressed prompt ─► │ optimized response                                  │ ─► quality evaluation ─► PostgreSQL
                     └─────────────────────────────────────────────────────┘    (embeddings + LLM judge)
```

## Features

| Area | What it does |
|---|---|
| **Cleaning** (`cleaning_service.py`) | Normalizes whitespace and line breaks. Removes duplicate paragraphs, sentences and words (grammatical repeats like "had had" are kept). Collapses repeated punctuation. Removes filler phrases from an allow-list. Code blocks, inline code and URLs are shielded and restored byte for byte. Every operation is counted. |
| **Compression** (`compression_service.py`) | Runs the real `llmlingua.PromptCompressor(use_llmlingua2=True)` with a configurable target rate and a minimum-retention floor. Long prompts are split into chunks; protected spans never reach the model. A **constraint guard** maps the model's output back onto the original words and puts back any negation, number, modal constraint, identifier, named entity or user term the model dropped. The model loads lazily, is cached as a thread-safe singleton and can be warmed in the background. If it fails to load you get either an explicit 503 or a clearly labelled `rule_based_fallback` result. The prompt is never truncated as a stand-in. |
| **Tokens** (`token_service.py`) | Exact counts from Gemini `countTokens` when a key is set. Otherwise a tiktoken `o200k_base` estimate, always labelled **Estimated**. After inference, the provider's own usage figures are stored and used. |
| **Eco & cost** (`eco_service.py`) | Linear per-token energy model with PUE, water (on-site and optional off-site), carbon, and an uncertainty band. Input and output pricing are separate. All coefficients can be edited. See [docs/ECO_METHODOLOGY.md](docs/ECO_METHODOLOGY.md). |
| **Environmental data sample** | Eco Analytics can display a fresh random sample of rows from the bundled `measurements_clean_nodate.csv`. These are reference measurements, separate from a user's prompt runs and eco estimates. |
| **Providers** (`llm_service.py`) | Gemini (`generateContent`) and Groq (OpenAI-compatible), called over REST with httpx. Supports temperature, max tokens, system prompt and JSON mode. Includes timeouts, retry with backoff on 429/5xx, typed errors, latency measurement and provider usage. Model lists are fetched live. |
| **Quality** (`quality_service.py`) | Sentence-Transformers similarity between the two responses. An LLM judge returns JSON scores for both responses plus violated instructions and contradictions. A structural check (no API call) tests whether constraints survived in the compressed prompt. Three cost modes: `full`, `economy`, `prompt_only`. Missing metrics are listed with the reason. |
| **App** | Seven pages: Dashboard, Playground, Comparison (word diff that highlights removed text), Eco Analytics (day/week/month/year), Quality Evaluation, History (search, filters, compare two runs, delete), Settings (encrypted API keys, defaults, tokenization, eco coefficients, pricing overrides). |

## Quick start (Docker)

```bash
cp .env.example .env
```

Edit `.env`. At minimum set `POSTGRES_PASSWORD`, `JWT_SECRET` and `ENCRYPTION_KEY` (the file shows how to generate them). `GEMINI_API_KEY` and `GROQ_API_KEY` are optional; users can also add their own keys in Settings.

```bash
docker compose up --build
```

* App: <http://localhost:8080>
* API docs (Swagger): <http://localhost:8000/api/docs>

On first start the backend runs `alembic upgrade head` and downloads the LLMLingua-2 weights (about 700 MB for the default BERT-base model) into the `models` volume. While that happens, the sidebar status shows *Loading LLMLingua-2…*. To bake the weights into the image instead:

```bash
PRELOAD_MODELS=true docker compose build backend
```

The image is CPU-only: PyTorch is installed from the CPU wheel index. Switch to `microsoft/llmlingua-2-xlm-roberta-large-meetingbank` with `LLMLINGUA_MODEL` for higher quality at higher latency.

## Local development

**Requirements:** Python 3.11+, Node 20+, PostgreSQL 14+.

### Backend

Install dependencies (CPU PyTorch first):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch
pip install -r requirements-dev.txt
```

Point it at your database and apply migrations:

```bash
export DATABASE_URL=postgresql+psycopg://promptopt:promptopt@localhost:5432/promptopt
alembic upgrade head
```

Start the API:

```bash
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The dev server runs on <http://localhost:5173> and proxies `/api` to `:8000`.

## Tests

```bash
cd backend && pytest
```

The tests need **no API keys, GPU or network**. Provider APIs are mocked at the HTTP layer with respx, using the real request and response shapes. LLMLingua-2 and Sentence-Transformers are replaced by fakes that follow their interfaces and behaviour. The suite covers cleaning, compression (including the constraint guard, code protection, chunking and fallback), token counting, the reduction formula, eco and cost math, both providers (success, auth errors, 429 retry, timeouts, model-not-found, model listing), all quality-evaluation modes and failure paths, every API endpoint (auth, validation, rate limiting, user isolation, encrypted keys) and full end-to-end pipeline runs.

Run against PostgreSQL instead of in-memory SQLite:

```bash
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/promptopt_test pytest
```

Run with the real LLMLingua-2 weights (downloads from Hugging Face):

```bash
RUN_MODEL_TESTS=1 pytest -m model
```

Frontend unit tests and type check:

```bash
cd frontend
npm test
npm run typecheck
```

## Project layout

```
backend/
  app/
    api/routes/        auth, optimize (pipeline + jobs + tokens), history (+ analytics), settings, health
    core/              config, security (bcrypt, JWT, Fernet), errors, rate limiting, redacting logger
    models/            SQLAlchemy ORM: users, optimization_history, inference_results,
                       quality_evaluations, eco_metrics, provider_credentials, user_settings
    schemas/           Pydantic request/response models
    services/          cleaning, compression, token, eco, llm, quality, diff, pipeline,
                       analytics, settings, jobs, catalog (models + prices)
  alembic/             migrations (0001_initial_schema)
  tests/               pytest suite (mocked providers and models)
frontend/
  src/pages/           Dashboard, Playground, Comparison, EcoAnalytics, Quality, History, Settings, Login
  src/components/      shadcn/ui primitives, layout, shared widgets (diff view, score ring, notices…)
  src/lib/             typed API client, types, formatters
docs/                  API.md, ECO_METHODOLOGY.md, openapi.json
backend/data/          measurements_clean_nodate.csv (local environmental reference data)
```

## Security

* Passwords are hashed with bcrypt (12 rounds, SHA-256 pre-hash so nothing past 72 bytes is silently dropped). Sessions use JWT access tokens.
* Provider API keys are **encrypted at rest** with Fernet (`ENCRYPTION_KEY`). They are never returned by the API (only a masked hint), never put in URLs (Gemini uses the `x-goog-api-key` header) and never logged. A redaction filter also scrubs key-like strings from log output.
* Logs record sizes and counts, never prompt text. Validation errors do not echo the input back.
* Sliding-window rate limits, a stricter one for LLM and model endpoints, and brute-force protection on auth. Input limits: prompt length, model-name pattern, bounded numeric parameters.
* CORS is restricted to configured origins. In Docker the frontend proxies `/api` from the same origin. With `ENVIRONMENT=production`, the backend refuses to start on default secrets.
* Every query is scoped to its user. Another user's IDs return 404.

## Notes and limitations

* The rate limiter and background job store are in-process. For several API replicas, move them to Redis or a task queue (the interfaces are deliberately small).
* Groq has no token-count endpoint, so token counts for Groq are estimates until inference returns exact usage.
* LLMLingua-2 was trained on English meeting transcripts (MeetingBank). Its compression quality on other domains and languages varies. Use the Quality page to check results on your own prompts.
* Environmental figures are estimates. Read [docs/ECO_METHODOLOGY.md](docs/ECO_METHODOLOGY.md) before quoting them.
* Reference model prices are dated in `catalog.py` and can be edited in Settings. Check current prices on the provider's pricing page.
