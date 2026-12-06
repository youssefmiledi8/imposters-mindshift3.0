"""Response schemas for environmental measurements."""
from __future__ import annotations

from pydantic import BaseModel


class MeasurementRecord(BaseModel):
    company: str
    model: str
    api_id: str
    host: str
    hardware: str
    size_class: str
    length_class: str
    output_tokens: int
    energy_wh: float
    energy_wh_min: float
    energy_wh_max: float
    energy_wh_std: float
    carbon_g: float
    water_site_ml: float
    water_source_ml: float
    pue: float
    carbon_g_per_kwh: float
    wue_site_l_per_kwh: float
    wue_source_l_per_kwh: float
    tokens_per_s: float
    ttft_s: float
    context_window_tokens: int
    intelligence_index: float | None
    is_outlier: bool


class MeasurementSample(BaseModel):
    source: str
    total_records: int
    records: list[MeasurementRecord]
