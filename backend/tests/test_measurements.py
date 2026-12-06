import csv

import pytest

from app.core.errors import AppError
from app.services import measurements_service


def _record(model: str) -> dict:
    return {
        "company": "OpenAI",
        "model": model,
        "api_id": f"{model}-api",
        "host": "Azure",
        "hardware": "DGX H100",
        "size_class": "Large",
        "length_class": "Short",
        "output_tokens": 300,
        "energy_wh": 0.1,
        "energy_wh_min": 0.05,
        "energy_wh_max": 0.2,
        "energy_wh_std": 0.01,
        "carbon_g": 0.02,
        "water_site_ml": 0.03,
        "water_source_ml": 0.04,
        "pue": 1.1,
        "carbon_g_per_kwh": 400,
        "wue_site_l_per_kwh": 1.0,
        "wue_source_l_per_kwh": 2.0,
        "tokens_per_s": 50,
        "ttft_s": 0.5,
        "context_window_tokens": 128000,
        "intelligence_index": None,
        "is_outlier": False,
    }


def test_load_measurements_parses_local_csv(tmp_path, monkeypatch):
    path = tmp_path / "measurements.csv"
    row = _record("sample-model")
    row["intelligence_index"] = ""
    row["is_outlier"] = "true"
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=sorted(measurements_service.REQUIRED_COLUMNS))
        writer.writeheader()
        writer.writerow(row)

    monkeypatch.setattr(measurements_service, "DATASET_PATH", path)
    measurements_service.load_measurements.cache_clear()
    try:
        records = measurements_service.load_measurements()
    finally:
        measurements_service.load_measurements.cache_clear()

    assert len(records) == 1
    assert records[0]["output_tokens"] == 300
    assert records[0]["intelligence_index"] is None
    assert records[0]["is_outlier"] is True


def test_random_sample_contains_only_dataset_records(monkeypatch):
    rows = (_record("model-a"), _record("model-b"), _record("model-c"))
    monkeypatch.setattr(measurements_service, "load_measurements", lambda: rows)

    result = measurements_service.random_sample(2)

    assert result["source"] == "measurements_clean_nodate.csv"
    assert result["total_records"] == 3
    assert len(result["records"]) == 2
    assert {row["model"] for row in result["records"]} <= {"model-a", "model-b", "model-c"}


def test_measurement_sample_endpoint_requires_auth(client):
    assert client.get("/api/measurements/sample").status_code == 401


def test_measurement_sample_endpoint_returns_local_records(auth_client, monkeypatch):
    rows = (_record("model-a"), _record("model-b"), _record("model-c"))
    monkeypatch.setattr(measurements_service, "load_measurements", lambda: rows)

    response = auth_client.get("/api/measurements/sample", params={"count": 2})

    assert response.status_code == 200
    result = response.json()
    assert result["source"] == "measurements_clean_nodate.csv"
    assert result["total_records"] == 3
    assert len(result["records"]) == 2
    assert all(record["company"] == "OpenAI" for record in result["records"])


@pytest.mark.parametrize("count", [0, 21])
def test_measurement_sample_endpoint_bounds_count(auth_client, count):
    assert auth_client.get("/api/measurements/sample", params={"count": count}).status_code == 422


@pytest.mark.parametrize("count", [0, 21])
def test_random_sample_rejects_out_of_range_count(count):
    with pytest.raises(AppError) as error:
        measurements_service.random_sample(count)

    assert error.value.status_code == 422
