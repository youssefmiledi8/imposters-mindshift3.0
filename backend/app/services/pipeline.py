"""End-to-end orchestration: clean -> compress -> count -> estimate -> infer -> evaluate -> persist."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import anyio
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError, ProviderNotConfiguredError
from app.models import EcoMetric, InferenceResult, OptimizationHistory, QualityEvaluation, User
from app.schemas import OptimizeRequest
from app.services import cleaning_service, compression_service, diff_service, eco_service, quality_service, \
    token_service
from app.services.llm_service import GenerationConfig, LLMResponse, get_provider
from app.services.settings_service import get_preferences, resolve_api_key

logger = logging.getLogger(__name__)


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


# ---------------------------------------------------------------------------------
# Optimization
# ---------------------------------------------------------------------------------
async def optimize(db: Session, user: User, req: OptimizeRequest) -> tuple[OptimizationHistory | None, dict]:
    prefs = get_preferences(db, user)
    t_total = time.perf_counter()

    t = time.perf_counter()
    cleaning = cleaning_service.clean_prompt(req.prompt, remove_fillers=req.remove_fillers)
    cleaning_ms = _ms(t)

    t = time.perf_counter()
    opts = compression_service.CompressionOptions(
        rate=req.rate, min_tokens_kept=req.min_tokens_kept, preserve_constraints=req.preserve_constraints,
        preserve_entities=req.preserve_entities, preserve_terms=req.preserve_terms)
    comp = await anyio.to_thread.run_sync(compression_service.compress, cleaning.cleaned, opts)
    compression_ms = _ms(t)

    t = time.perf_counter()
    api_key = resolve_api_key(db, user, req.provider) if prefs.get("use_provider_token_count", True) else ""
    stats = await token_service.compute_stats(req.prompt, cleaning.cleaned, comp.compressed,
                                              req.provider, req.model, api_key)
    tokens_ms = _ms(t)

    eco = eco_service.estimate_savings(
        provider=req.provider, model=req.model, input_tokens_saved=stats.tokens_saved,
        token_source="provider_count" if stats.exact else "estimate",
        coefficients=eco_service.EcoCoefficients.from_prefs(prefs.get("eco")),
        pricing_overrides=prefs.get("pricing_overrides"))

    timings = {"cleaning_ms": cleaning_ms, "compression_ms": compression_ms, "token_count_ms": tokens_ms,
               "total_ms": _ms(t_total)}
    warnings = list(comp.warnings) + list(eco.warnings)
    if stats.note and not stats.exact:
        warnings.append(stats.note)

    opt: OptimizationHistory | None = None
    if req.save:
        opt = OptimizationHistory(
            user_id=user.id, original_prompt=req.prompt, cleaned_prompt=cleaning.cleaned,
            compressed_prompt=comp.compressed, provider=req.provider, model=req.model,
            original_tokens=stats.original_tokens, cleaned_tokens=stats.cleaned_tokens,
            compressed_tokens=stats.compressed_tokens, tokens_saved=stats.tokens_saved,
            compression_percentage=stats.reduction_percentage, token_count_method=stats.method,
            token_count_exact=stats.exact, compression_method=comp.method, target_rate=req.rate,
            processing_time_ms=timings["total_ms"],
            details={"tokens": stats.as_dict(), "compression": comp.metadata(), "cleaning": cleaning.as_dict(),
                     "timings": timings, "warnings": warnings, "preserve_terms": req.preserve_terms},
        )
        opt.eco = _eco_row(eco)
        db.add(opt)
        db.commit()
        db.refresh(opt)

    out = {
        "id": opt.id if opt else None, "created_at": opt.created_at if opt else None,
        "original_prompt": req.prompt, "cleaned_prompt": cleaning.cleaned, "compressed_prompt": comp.compressed,
        "provider": req.provider, "model": req.model, "tokens": stats.as_dict(), "compression": comp.metadata(),
        "cleaning": cleaning.as_dict(), "eco": eco.as_dict(),
        "diff": diff_service.word_diff(req.prompt, comp.compressed), "timings": timings, "warnings": warnings,
    }
    return opt, out


def _eco_row(eco: eco_service.EcoEstimate) -> EcoMetric:
    return EcoMetric(estimated_energy_saved=eco.energy_wh, estimated_water_saved=eco.water_ml,
                     estimated_cost_saved=eco.cost_saved_usd or 0.0, estimated_carbon_saved=eco.carbon_g,
                     estimation_method=f"{eco.estimation_method}|{eco.token_source}", details=eco.as_dict())


# ---------------------------------------------------------------------------------
# Inference
# ---------------------------------------------------------------------------------
async def generate_pair(db: Session, user: User, *, provider: str, model: str, baseline_prompt: str | None,
                        optimized_prompt: str, gen: GenerationConfig) -> tuple[dict[str, LLMResponse | None], dict]:
    """Run baseline & optimized generations concurrently with identical settings."""
    api_key = resolve_api_key(db, user, provider)
    llm = get_provider(provider, api_key)  # raises ProviderNotConfiguredError
    jobs = {"optimized": llm.generate(optimized_prompt, model, gen)}
    if baseline_prompt is not None:
        jobs["baseline"] = llm.generate(baseline_prompt, model, gen)
    results = await asyncio.gather(*jobs.values(), return_exceptions=True)
    out: dict[str, LLMResponse | None] = {}
    errors: dict[str, str] = {}
    for name, res in zip(jobs.keys(), results):
        if isinstance(res, BaseException):
            out[name] = None
            errors[name] = res.message if isinstance(res, AppError) else type(res).__name__
            logger.warning("%s generation failed: %s", name, errors[name])
        else:
            out[name] = res
    return out, errors


def _save_inference(db: Session, opt: OptimizationHistory, provider: str, model: str, gen: GenerationConfig,
                    res: dict[str, LLMResponse | None], errors: dict) -> InferenceResult:
    inf = opt.inference or InferenceResult(optimization_id=opt.id)
    b, o = res.get("baseline"), res.get("optimized")
    inf.provider, inf.model = provider, model
    inf.temperature, inf.max_output_tokens = gen.temperature, gen.max_output_tokens
    if b is not None or "baseline" in errors:
        inf.baseline_response = b.text if b else None
        inf.baseline_input_tokens = b.input_tokens if b else None
        inf.baseline_output_tokens = b.output_tokens if b else None
        inf.baseline_latency = b.latency_ms if b else None
    if o is not None or "optimized" in errors:
        inf.optimized_response = o.text if o else None
        inf.input_tokens = o.input_tokens if o else None
        inf.output_tokens = o.output_tokens if o else None
        inf.latency = o.latency_ms if o else None
    inf.usage_source = "provider" if any(r and r.usage_source == "provider" for r in (b, o)) else "unavailable"
    inf.errors = errors
    opt.inference = inf
    db.add(inf)
    return inf


def _refresh_eco_with_usage(db: Session, user: User, opt: OptimizationHistory) -> None:
    """Replace token estimates with provider-reported usage when both runs reported it."""
    inf = opt.inference
    if not inf or inf.baseline_input_tokens is None or inf.input_tokens is None:
        return
    prefs = get_preferences(db, user)
    out_saved = None
    if inf.baseline_output_tokens is not None and inf.output_tokens is not None:
        out_saved = inf.baseline_output_tokens - inf.output_tokens
    eco = eco_service.estimate_savings(
        provider=opt.provider, model=opt.model, input_tokens_saved=inf.baseline_input_tokens - inf.input_tokens,
        output_tokens_saved=out_saved, token_source="provider_usage",
        coefficients=eco_service.EcoCoefficients.from_prefs(prefs.get("eco")),
        pricing_overrides=prefs.get("pricing_overrides"))
    row = _eco_row(eco)
    if opt.eco is None:
        opt.eco = row
    else:
        for col in ("estimated_energy_saved", "estimated_water_saved", "estimated_cost_saved",
                    "estimated_carbon_saved", "estimation_method", "details"):
            setattr(opt.eco, col, getattr(row, col))


def inference_out(inf: InferenceResult | None) -> dict | None:
    if inf is None:
        return None

    def side(text, it, ot, lat):
        if text is None:
            return None
        return {"text": text, "provider": inf.provider, "model": inf.model, "input_tokens": it,
                "output_tokens": ot, "reasoning_tokens": None, "latency_ms": lat or 0.0, "finish_reason": None,
                "usage_source": inf.usage_source}

    return {"provider": inf.provider, "model": inf.model, "temperature": inf.temperature,
            "max_output_tokens": inf.max_output_tokens,
            "baseline": side(inf.baseline_response, inf.baseline_input_tokens, inf.baseline_output_tokens,
                             inf.baseline_latency),
            "optimized": side(inf.optimized_response, inf.input_tokens, inf.output_tokens, inf.latency),
            "errors": inf.errors or {}}


# ---------------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------------
def get_owned(db: Session, user: User, optimization_id: int) -> OptimizationHistory:
    opt = db.get(OptimizationHistory, optimization_id)
    if opt is None or opt.user_id != user.id:
        raise NotFoundError(f"Optimization {optimization_id} not found")
    return opt


async def evaluate(db: Session, user: User, opt: OptimizationHistory, *, mode: str, gen: GenerationConfig,
                   regenerate: bool = False) -> dict:
    prefs = get_preferences(db, user)
    gen_errors: dict[str, str] = {}
    inf = opt.inference
    if mode != "prompt_only":
        need_b = regenerate or inf is None or not inf.baseline_response
        need_o = regenerate or inf is None or not inf.optimized_response
        if need_b or need_o:
            if need_o and not need_b:  # keep both sides on identical settings
                need_b = True
            res, gen_errors = await generate_pair(
                db, user, provider=opt.provider, model=opt.model,
                baseline_prompt=opt.cleaned_prompt if need_b else None, optimized_prompt=opt.compressed_prompt,
                gen=gen)
            inf = _save_inference(db, opt, opt.provider, opt.model, gen, res, gen_errors)
            _refresh_eco_with_usage(db, user, opt)
            db.commit()
        else:
            gen_errors = dict(inf.errors or {})

    judge = judge_model = None
    if mode == "full":
        jp = prefs.get("judge_provider") or opt.provider
        judge_model = prefs.get("judge_model") or (opt.model if jp == opt.provider else None) or \
            prefs["default_models"].get(jp)
        key = resolve_api_key(db, user, jp)
        if key:
            judge = get_provider(jp, key)

    report = await quality_service.evaluate(
        mode=mode, cleaned_prompt=opt.cleaned_prompt, compressed_prompt=opt.compressed_prompt,
        baseline_response=inf.baseline_response if inf else None,
        optimized_response=inf.optimized_response if inf else None, judge=judge, judge_model=judge_model,
        preserve_terms=(opt.details or {}).get("preserve_terms"), generation_errors=gen_errors)
    q = opt.quality or QualityEvaluation(optimization_id=opt.id)
    for k in ("semantic_similarity", "instruction_preservation", "relevance", "factual_consistency",
              "completeness", "overall_score", "verdict", "mode"):
        setattr(q, k, getattr(report, k))
    q.details = report.as_dict()
    opt.quality = q
    db.add(q)
    db.commit()
    return report.as_dict()


async def optimize_and_run(db: Session, user: User, req) -> dict:
    opt_req = OptimizeRequest.model_validate(
        {**req.model_dump(include=set(OptimizeRequest.model_fields)), "save": True})
    opt, out = await optimize(db, user, opt_req)
    assert opt is not None
    gen = GenerationConfig(temperature=req.temperature, max_output_tokens=req.max_output_tokens,
                           system_prompt=req.system_prompt)
    try:
        res, errors = await generate_pair(db, user, provider=req.provider, model=req.model,
                                          baseline_prompt=opt.cleaned_prompt if req.run_baseline else None,
                                          optimized_prompt=opt.compressed_prompt, gen=gen)
    except ProviderNotConfiguredError:
        db.delete(opt)  # do not keep a half-run record when the provider is not configured
        db.commit()
        raise
    _save_inference(db, opt, req.provider, req.model, gen, res, errors)
    _refresh_eco_with_usage(db, user, opt)
    db.commit()
    db.refresh(opt)
    out["inference"] = inference_out(opt.inference)
    out["eco"] = opt.eco.details if opt.eco else out["eco"]
    if req.eval_mode and (req.run_baseline or req.eval_mode == "prompt_only"):
        out["quality"] = await evaluate(db, user, opt, mode=req.eval_mode, gen=gen)
    return out


def serialize(opt: OptimizationHistory) -> dict[str, Any]:
    d = opt.details or {}
    return {
        "id": opt.id, "created_at": opt.created_at, "original_prompt": opt.original_prompt,
        "cleaned_prompt": opt.cleaned_prompt, "compressed_prompt": opt.compressed_prompt,
        "provider": opt.provider, "model": opt.model,
        "tokens": d.get("tokens") or {
            "original_tokens": opt.original_tokens, "cleaned_tokens": opt.cleaned_tokens,
            "compressed_tokens": opt.compressed_tokens, "tokens_saved": opt.tokens_saved,
            "cleaning_saved": opt.original_tokens - opt.cleaned_tokens,
            "compression_saved": opt.cleaned_tokens - opt.compressed_tokens,
            "reduction_percentage": opt.compression_percentage, "method": opt.token_count_method,
            "exact": opt.token_count_exact, "note": ""},
        "compression": d.get("compression", {"method": opt.compression_method}),
        "cleaning": d.get("cleaning", {}), "eco": opt.eco.details if opt.eco else {},
        "diff": diff_service.word_diff(opt.original_prompt, opt.compressed_prompt),
        "timings": d.get("timings", {}), "warnings": d.get("warnings", []),
        "inference": inference_out(opt.inference),
        "quality": opt.quality.details if opt.quality else None,
    }
