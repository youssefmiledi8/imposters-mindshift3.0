from __future__ import annotations

from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.core.rate_limit import rate_limit_default
from app.db.session import get_db
from app.models import OptimizationHistory, User
from app.schemas import HistoryPage, OptimizationOut, Provider
from app.services import analytics_service, pipeline

router = APIRouter(tags=["history"], dependencies=[Depends(rate_limit_default)])


@router.get("/history", response_model=HistoryPage)
def list_history(search: str | None = Query(None, max_length=200), provider: Provider | None = None,
                 date_from: date | None = None, date_to: date | None = None,
                 page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(OptimizationHistory).where(OptimizationHistory.user_id == user.id)
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        q = q.where(or_(OptimizationHistory.original_prompt.ilike(like, escape="\\"),
                        OptimizationHistory.compressed_prompt.ilike(like, escape="\\"),
                        OptimizationHistory.model.ilike(like, escape="\\")))
    if provider:
        q = q.where(OptimizationHistory.provider == provider)
    if date_from:
        q = q.where(OptimizationHistory.created_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        q = q.where(OptimizationHistory.created_at <= datetime.combine(date_to, time.max, tzinfo=timezone.utc))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.options(selectinload(OptimizationHistory.quality), selectinload(OptimizationHistory.eco),
                                selectinload(OptimizationHistory.inference))
                      .order_by(OptimizationHistory.created_at.desc(), OptimizationHistory.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    items = [{
        "id": r.id, "created_at": r.created_at, "provider": r.provider, "model": r.model,
        "preview": r.original_prompt[:160], "original_tokens": r.original_tokens,
        "compressed_tokens": r.compressed_tokens, "tokens_saved": r.tokens_saved,
        "compression_percentage": r.compression_percentage, "compression_method": r.compression_method,
        "token_count_exact": r.token_count_exact, "has_inference": r.inference is not None,
        "has_quality": r.quality is not None, "overall_score": r.quality.overall_score if r.quality else None,
        "estimated_cost_saved": r.eco.estimated_cost_saved if r.eco else None,
    } for r in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/history/{item_id}", response_model=OptimizationOut)
def get_history(item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return pipeline.serialize(pipeline.get_owned(db, user, item_id))


@router.delete("/history/{item_id}", status_code=204)
def delete_history(item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(pipeline.get_owned(db, user, item_id))
    db.commit()
    return Response(status_code=204)


@router.get("/analytics")
def analytics(period: str = Query("month", pattern="^(day|week|month|year|all)$"), provider: Provider | None = None,
              db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return analytics_service.compute(db, user, period, provider)
