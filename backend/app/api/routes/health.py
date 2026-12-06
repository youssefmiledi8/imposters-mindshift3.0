from __future__ import annotations

import logging

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import engine
from app.services.compression_service import model_manager, preload_in_background
from app.services.quality_service import embedding_manager

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health")
def health(reload_models: bool = Query(False, description="Retry loading models that previously failed")):
    s = get_settings()
    db_ok, db_error = True, None
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        db_ok, db_error = False, type(exc).__name__
        logger.error("Database health check failed: %s", db_error)
    if reload_models:
        model_manager.retry()
        embedding_manager.retry()
        preload_in_background()
    status = "ok" if db_ok else "degraded"
    return {
        "status": status, "version": "1.0.0", "environment": s.environment,
        "database": {"ok": db_ok, "error": db_error},
        "compression_model": model_manager.info(),
        "embedding_model": embedding_manager.info(),
        "providers_server_configured": {"gemini": bool(s.gemini_api_key), "groq": bool(s.groq_api_key)},
        "compression_fallback_enabled": s.compression_allow_fallback,
    }
