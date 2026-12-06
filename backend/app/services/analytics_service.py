"""Aggregations for the dashboard and eco analytics pages. Everything is computed from
stored rows: there are no placeholder numbers. An empty history returns zeros/empty series."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import OptimizationHistory, User

PERIODS = {
    "day": (timedelta(days=1), "hour"),
    "week": (timedelta(days=7), "day"),
    "month": (timedelta(days=30), "day"),
    "year": (timedelta(days=365), "month"),
    "all": (None, "month"),
}


def _bucket_key(dt: datetime, unit: str) -> str:
    if unit == "hour":
        return dt.strftime("%Y-%m-%dT%H:00")
    if unit == "day":
        return dt.strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m")


def _buckets(start: datetime, end: datetime, unit: str) -> list[str]:
    keys, cur = [], start
    if unit == "hour":
        cur = cur.replace(minute=0, second=0, microsecond=0)
        step = timedelta(hours=1)
    elif unit == "day":
        cur = cur.replace(hour=0, minute=0, second=0, microsecond=0)
        step = timedelta(days=1)
    else:
        cur = cur.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        step = None
    while cur <= end:
        keys.append(_bucket_key(cur, unit))
        if step:
            cur += step
        else:
            cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    return keys


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute(db: Session, user: User, period: str = "month", provider: str | None = None) -> dict:
    span, unit = PERIODS.get(period, PERIODS["month"])
    now = datetime.now(timezone.utc)
    q = (select(OptimizationHistory).where(OptimizationHistory.user_id == user.id)
         .options(selectinload(OptimizationHistory.eco), selectinload(OptimizationHistory.quality),
                  selectinload(OptimizationHistory.inference))
         .order_by(OptimizationHistory.created_at))
    if span:
        q = q.where(OptimizationHistory.created_at >= now - span)
    if provider:
        q = q.where(OptimizationHistory.provider == provider)
    rows = list(db.scalars(q))

    totals = {"prompts_optimized": len(rows), "original_tokens": 0, "compressed_tokens": 0, "tokens_saved": 0,
              "energy_wh": 0.0, "energy_wh_low": 0.0, "energy_wh_high": 0.0, "water_ml": 0.0, "carbon_g": 0.0,
              "cost_usd": 0.0, "with_inference": 0, "with_quality": 0, "exact_token_counts": 0,
              "provider_usage_eco": 0}
    series: dict[str, dict] = defaultdict(lambda: {"prompts": 0, "tokens_saved": 0, "original_tokens": 0,
                                                    "energy_wh": 0.0, "water_ml": 0.0, "cost_usd": 0.0,
                                                    "carbon_g": 0.0, "reduction_sum": 0.0})
    by_provider: dict[str, dict] = defaultdict(lambda: {"prompts": 0, "tokens_saved": 0, "cost_usd": 0.0})
    by_model: dict[str, dict] = defaultdict(lambda: {"prompts": 0, "tokens_saved": 0, "reduction_sum": 0.0})
    quality_scores = defaultdict(list)
    reductions = []

    for r in rows:
        created = _aware(r.created_at)
        totals["original_tokens"] += r.original_tokens
        totals["compressed_tokens"] += r.compressed_tokens
        totals["tokens_saved"] += r.tokens_saved
        totals["exact_token_counts"] += int(bool(r.token_count_exact))
        reductions.append(r.compression_percentage)
        b = series[_bucket_key(created, unit)]
        b["prompts"] += 1
        b["tokens_saved"] += r.tokens_saved
        b["original_tokens"] += r.original_tokens
        b["reduction_sum"] += r.compression_percentage
        p = by_provider[r.provider]
        p["prompts"] += 1
        p["tokens_saved"] += r.tokens_saved
        m = by_model[f"{r.provider}/{r.model}"]
        m["prompts"] += 1
        m["tokens_saved"] += r.tokens_saved
        m["reduction_sum"] += r.compression_percentage
        if r.eco:
            d = r.eco.details or {}
            totals["energy_wh"] += r.eco.estimated_energy_saved
            totals["energy_wh_low"] += d.get("energy_wh_low", 0.0)
            totals["energy_wh_high"] += d.get("energy_wh_high", 0.0)
            totals["water_ml"] += r.eco.estimated_water_saved
            totals["carbon_g"] += r.eco.estimated_carbon_saved
            totals["cost_usd"] += r.eco.estimated_cost_saved
            totals["provider_usage_eco"] += int(d.get("token_source") == "provider_usage")
            b["energy_wh"] += r.eco.estimated_energy_saved
            b["water_ml"] += r.eco.estimated_water_saved
            b["cost_usd"] += r.eco.estimated_cost_saved
            b["carbon_g"] += r.eco.estimated_carbon_saved
            p["cost_usd"] += r.eco.estimated_cost_saved
        if r.inference:
            totals["with_inference"] += 1
        if r.quality:
            totals["with_quality"] += 1
            for k in ("semantic_similarity", "instruction_preservation", "relevance", "factual_consistency",
                      "completeness", "overall_score"):
                v = getattr(r.quality, k)
                if v is not None:
                    quality_scores[k].append(v)

    totals["avg_reduction_percentage"] = round(sum(reductions) / len(reductions), 2) if reductions else 0.0
    totals["weighted_reduction_percentage"] = (
        round(totals["tokens_saved"] / totals["original_tokens"] * 100, 2) if totals["original_tokens"] else 0.0)
    for k in ("energy_wh", "energy_wh_low", "energy_wh_high", "water_ml", "carbon_g"):
        totals[k] = round(totals[k], 6)
    totals["cost_usd"] = round(totals["cost_usd"], 8)

    if rows:
        start = now - span if span else _aware(rows[0].created_at)
        keys = _buckets(start, now, unit)
    else:
        keys = _buckets(now - span, now, unit) if span else []
    timeseries = []
    for k in keys:
        b = series.get(k)
        entry = {"bucket": k, "prompts": 0, "tokens_saved": 0, "energy_wh": 0.0, "water_ml": 0.0,
                 "cost_usd": 0.0, "carbon_g": 0.0, "avg_reduction": 0.0}
        if b:
            entry.update({kk: (round(v, 6) if isinstance(v, float) else v) for kk, v in b.items()
                          if kk not in ("reduction_sum", "original_tokens")})
            entry["avg_reduction"] = round(b["reduction_sum"] / b["prompts"], 2)
        timeseries.append(entry)

    recent = [{
        "id": r.id, "created_at": r.created_at, "provider": r.provider, "model": r.model,
        "preview": r.original_prompt[:120], "tokens_saved": r.tokens_saved,
        "compression_percentage": r.compression_percentage,
        "overall_score": r.quality.overall_score if r.quality else None,
    } for r in reversed(rows[-8:])]

    return {
        "period": period, "bucket_unit": unit, "generated_at": now, "totals": totals, "timeseries": timeseries,
        "by_provider": [{"provider": k, **v} for k, v in by_provider.items()],
        "by_model": [{"model": k, "prompts": v["prompts"], "tokens_saved": v["tokens_saved"],
                      "avg_reduction": round(v["reduction_sum"] / v["prompts"], 2)} for k, v in by_model.items()],
        "quality_averages": {k: round(sum(v) / len(v), 4) for k, v in quality_scores.items()},
        "quality_samples": {k: len(v) for k, v in quality_scores.items()},
        "recent": recent,
        "estimates_note": ("Energy, water, carbon and cost figures are estimates derived from token counts with "
                           "configurable coefficients. They are not measured values."),
    }
