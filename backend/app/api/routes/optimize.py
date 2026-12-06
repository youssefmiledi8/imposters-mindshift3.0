"""Core pipeline endpoints: /optimize, /inference, /optimize-and-run, /evaluate, /tokens/count, /jobs."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import rate_limit_default, rate_limit_llm
from app.db.session import SessionLocal, get_db
from app.models import User
from app.schemas import (EvaluateRequest, InferenceOut, InferenceRequest, JobOut, OptimizationOut,
                         OptimizeAndRunRequest, OptimizeRequest, QualityOut, TokenCountRequest, TokenCountResponse)
from app.services import jobs, pipeline, token_service
from app.services.llm_service import GenerationConfig
from app.services.settings_service import get_preferences, resolve_api_key

router = APIRouter(tags=["pipeline"])


@router.post("/optimize", response_model=OptimizationOut, dependencies=[Depends(rate_limit_llm)])
async def optimize(body: OptimizeRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Clean + compress (LLMLingua-2) + count tokens + estimate savings. No LLM generation."""
    _, out = await pipeline.optimize(db, user, body)
    return out


@router.post("/inference", response_model=InferenceOut, dependencies=[Depends(rate_limit_llm)])
async def inference(body: InferenceRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Send a prompt (raw, or a variant of a saved optimization) to the selected provider."""
    gen = GenerationConfig(temperature=body.temperature, max_output_tokens=body.max_output_tokens,
                           system_prompt=body.system_prompt)
    if body.optimization_id is not None:
        opt = pipeline.get_owned(db, user, body.optimization_id)
        prompt = {"compressed": opt.compressed_prompt, "cleaned": opt.cleaned_prompt,
                  "original": opt.original_prompt}[body.variant]
    elif body.prompt:
        prompt = body.prompt
    else:
        raise AppError("Provide either 'prompt' or 'optimization_id'", code="validation_error", status_code=422)
    res, errors = await pipeline.generate_pair(db, user, provider=body.provider, model=body.model,
                                               baseline_prompt=None, optimized_prompt=prompt, gen=gen)
    if errors.get("optimized"):
        raise AppError(errors["optimized"], code="provider_error", status_code=502)
    o = res["optimized"]
    return {"provider": body.provider, "model": body.model, "temperature": gen.temperature,
            "max_output_tokens": gen.max_output_tokens, "optimized": o.as_dict() if o else None, "errors": errors}


@router.post("/optimize-and-run", response_model=OptimizationOut, dependencies=[Depends(rate_limit_llm)])
async def optimize_and_run(body: OptimizeAndRunRequest, db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    """Full pipeline: optimize, generate baseline (cleaned prompt) and optimized (compressed prompt)
    responses with identical settings, then evaluate quality according to `eval_mode`."""
    return await pipeline.optimize_and_run(db, user, body)


@router.post("/evaluate", response_model=QualityOut, dependencies=[Depends(rate_limit_llm)],
             responses={202: {"model": JobOut}})
async def evaluate(body: EvaluateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Evaluate a saved optimization. Generates any missing responses first (unless mode=prompt_only).
    With `background=true` returns 202 + job id; poll GET /api/jobs/{job_id}."""
    opt = pipeline.get_owned(db, user, body.optimization_id)
    gen = GenerationConfig(temperature=body.temperature, max_output_tokens=body.max_output_tokens,
                           system_prompt=body.system_prompt)
    if not body.background:
        return await pipeline.evaluate(db, user, opt, mode=body.mode, gen=gen, regenerate=body.regenerate)

    user_id, opt_id = user.id, opt.id

    async def run() -> dict:
        with SessionLocal() as s:
            u = s.get(User, user_id)
            o = pipeline.get_owned(s, u, opt_id)
            return await pipeline.evaluate(s, u, o, mode=body.mode, gen=gen, regenerate=body.regenerate)

    job = jobs.submit(user.id, run)
    return JSONResponse(status_code=202, content={"job_id": job.id, "status": job.status})


@router.get("/jobs/{job_id}", response_model=JobOut, dependencies=[Depends(rate_limit_default)])
async def job_status(job_id: str, user: User = Depends(get_current_user)):
    job = jobs.get(job_id, user.id)
    if job is None:
        raise NotFoundError("Job not found")
    return {"job_id": job.id, "status": job.status, "result": job.result, "error": job.error}


@router.post("/tokens/count", response_model=TokenCountResponse, dependencies=[Depends(rate_limit_default)])
async def count_tokens(body: TokenCountRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    prefs = get_preferences(db, user)
    key = resolve_api_key(db, user, body.provider) if body.provider and prefs.get("use_provider_token_count") else ""
    counts, method, exact, note = await token_service.count_many(body.texts, body.provider, body.model, key)
    return {"counts": counts, "method": method, "exact": exact, "note": note}
