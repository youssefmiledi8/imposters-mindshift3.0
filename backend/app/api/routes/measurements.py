from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user
from app.core.rate_limit import rate_limit_default
from app.schemas.measurements import MeasurementSample
from app.services.measurements_service import random_sample

router = APIRouter(
    tags=["measurements"],
    dependencies=[Depends(rate_limit_default), Depends(get_current_user)],
)


@router.get("/measurements/sample", response_model=MeasurementSample)
def sample_measurements(count: int = Query(6, ge=1, le=20)):
    return random_sample(count)
