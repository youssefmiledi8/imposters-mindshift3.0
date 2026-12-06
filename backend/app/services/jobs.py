"""Minimal in-process background job registry for long-running evaluations.

Jobs live in memory and are scoped to the user who created them. For multi-instance
deployments, swap this for a task queue (e.g. Celery/RQ/Arq) - the route contract
(POST returns job_id, GET /api/jobs/{id} polls) stays the same.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.core.errors import AppError

logger = logging.getLogger(__name__)
MAX_JOBS = 500


@dataclass
class Job:
    id: str
    user_id: int
    status: str = "pending"
    result: dict | None = None
    error: dict | None = None
    task: asyncio.Task | None = field(default=None, repr=False)


_jobs: "OrderedDict[str, Job]" = OrderedDict()


def submit(user_id: int, fn: Callable[[], Awaitable[dict]]) -> Job:
    job = Job(id=uuid.uuid4().hex, user_id=user_id)
    _jobs[job.id] = job
    while len(_jobs) > MAX_JOBS:
        _jobs.popitem(last=False)

    async def runner():
        job.status = "running"
        try:
            job.result = await fn()
            job.status = "succeeded"
        except AppError as exc:
            job.status, job.error = "failed", {"code": exc.code, "message": exc.message}
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Background job failed")
            job.status, job.error = "failed", {"code": "internal_error", "message": type(exc).__name__}

    job.task = asyncio.create_task(runner())
    return job


def get(job_id: str, user_id: int) -> Job | None:
    job = _jobs.get(job_id)
    return job if job and job.user_id == user_id else None
