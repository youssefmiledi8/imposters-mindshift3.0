"""Random samples from the local environmental measurements CSV."""
from __future__ import annotations

import csv
import random
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.errors import AppError

DATASET_PATH = Path(__file__).resolve().parents[2] / "data" / "measurements_clean_nodate.csv"
REQUIRED_COLUMNS = {
    "company", "model", "api_id", "host", "hardware", "size_class", "length_class", "output_tokens",
    "energy_wh", "energy_wh_min", "energy_wh_max", "energy_wh_std", "carbon_g", "water_site_ml",
    "water_source_ml", "pue", "carbon_g_per_kwh", "wue_site_l_per_kwh", "wue_source_l_per_kwh",
    "tokens_per_s", "ttft_s", "context_window_tokens", "intelligence_index", "is_outlier",
}


def _float(row: dict[str, str], field: str, *, optional: bool = False) -> float | None:
    value = (row[field] or "").strip()
    if not value and optional:
        return None
    return float(value)


def _integer(row: dict[str, str], field: str) -> int:
    value = _float(row, field)
    if value is None or not value.is_integer():
        raise ValueError(f"{field} must be an integer")
    return int(value)


def _parse_row(row: dict[str, str], line_number: int) -> dict[str, Any]:
    try:
        result: dict[str, Any] = {
            field: (row[field] or "").strip()
            for field in ("company", "model", "api_id", "host", "hardware", "size_class", "length_class")
        }
        result.update({
            field: _float(row, field)
            for field in ("energy_wh", "energy_wh_min", "energy_wh_max", "energy_wh_std", "carbon_g",
                          "water_site_ml", "water_source_ml", "pue", "carbon_g_per_kwh", "wue_site_l_per_kwh",
                          "wue_source_l_per_kwh", "tokens_per_s", "ttft_s")
        })
        result.update({
            "output_tokens": _integer(row, "output_tokens"),
            "context_window_tokens": _integer(row, "context_window_tokens"),
            "intelligence_index": _float(row, "intelligence_index", optional=True),
        })
        outlier = (row["is_outlier"] or "").strip().lower()
        if outlier not in {"true", "false"}:
            raise ValueError("is_outlier must be true or false")
        result["is_outlier"] = outlier == "true"
        return result
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise AppError(
            f"The local measurements dataset has an invalid value on line {line_number}.",
            code="dataset_invalid",
            status_code=503,
        ) from exc


@lru_cache(maxsize=1)
def load_measurements() -> tuple[dict[str, Any], ...]:
    try:
        with DATASET_PATH.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
            if missing:
                raise AppError(
                    "The local measurements dataset is missing required columns.",
                    code="dataset_invalid",
                    status_code=503,
                    details={"columns": sorted(missing)},
                )
            rows = tuple(_parse_row(row, line_number) for line_number, row in enumerate(reader, start=2))
    except FileNotFoundError as exc:
        raise AppError(
            "The local measurements dataset is unavailable.",
            code="dataset_unavailable",
            status_code=503,
        ) from exc
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise AppError(
            "The local measurements dataset could not be read.",
            code="dataset_unavailable",
            status_code=503,
        ) from exc

    if not rows:
        raise AppError(
            "The local measurements dataset contains no records.",
            code="dataset_invalid",
            status_code=503,
        )
    return rows


def random_sample(count: int = 6) -> dict[str, Any]:
    if not 1 <= count <= 20:
        raise AppError("Sample count must be between 1 and 20.", code="validation_error", status_code=422)
    rows = load_measurements()
    if count > len(rows):
        raise AppError("The dataset contains fewer records than requested.", code="validation_error", status_code=422)
    return {
        "source": DATASET_PATH.name,
        "total_records": len(rows),
        "records": random.sample(rows, count),
    }
