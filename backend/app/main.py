"""FastAPI application entry point."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, health, history, measurements, optimize, settings
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import Base, engine
from app.services.compression_service import preload_in_background

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if s.db_auto_create:
        import app.models  # noqa: F401  (register tables)

        Base.metadata.create_all(engine)
    if s.llmlingua_preload:
        preload_in_background()
    if s.embedding_preload:
        from app.services.quality_service import embedding_manager

        threading.Thread(target=embedding_manager.get, daemon=True).start()
    logger.info("%s started (%s)", s.app_name, s.environment)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level)
    app = FastAPI(
        title=s.app_name, version="1.0.0", lifespan=lifespan,
        description="LLM prompt compression (LLMLingua-2), token & cost accounting, environmental impact "
                    "estimation and baseline-vs-optimized quality evaluation for Gemini and Groq.",
        docs_url=f"{s.api_prefix}/docs", redoc_url=f"{s.api_prefix}/redoc", openapi_url=f"{s.api_prefix}/openapi.json",
    )
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type"])
    register_exception_handlers(app)
    for r in (health.router, auth.router, optimize.router, history.router, measurements.router, settings.router):
        app.include_router(r, prefix=s.api_prefix)
    return app


app = create_app()
