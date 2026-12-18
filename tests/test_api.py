"""Endpoint contracts."""
from __future__ import annotations


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["model_loaded"] is True
    assert body["dataset_rows"] == 2484


def test_stations(client):
    body = client.get("/api/stations").json()
    assert body["count"] == 27
    assert len(body["stations"]) == 27
    # every station carries coordinates and an observation count
    for s in body["stations"]:
        assert -90 <= s["latitude"] <= 90
        assert -180 <= s["longitude"] <= 180
        assert s["observations"] > 0


def test_overview_shape_and_filters(client):
    full = client.get("/api/overview").json()
    assert full["kpis"]["observations"] == 2484
    assert full["kpis"]["stations"] == 27
    assert len(full["aqi_trend"]) > 0

    one = client.get("/api/overview?stations=Kurla").json()
    assert one["kpis"]["stations"] == 1
    assert one["kpis"]["observations"] < full["kpis"]["observations"]


def test_overview_previous_period_delta(client):
    body = client.get("/api/overview?start=2023-11-01&end=2023-11-30").json()
    assert body["kpis"]["prev_observations"] > 0
    assert body["kpis"]["delta_aqi"] is not None


def test_bad_date_range_rejected(client):
    r = client.get("/api/overview?start=2023-12-31&end=2023-10-01")
    assert r.status_code == 422


def test_air_quality_pollutant_switch(client):
    for pollutant, unit in [("PM25", "µg/m³"), ("PM10", "µg/m³"), ("NO2", "µg/m³"), ("SO2", "µg/m³")]:
        body = client.get(f"/api/air-quality?pollutant={pollutant}").json()
        assert body["pollutant"] == pollutant
        assert body["unit"] == unit
        assert body["summary"]["avg_concentration"] > 0
    assert client.get("/api/air-quality?pollutant=CO").status_code == 422


def test_noise_reports_both_means_and_caveat(client):
    body = client.get("/api/noise").json()
    k = body["kpis"]
    assert k["avg_noise_energy_equivalent"] >= k["avg_noise_arithmetic"]
    assert "not a physically equivalent" in body["notes"]["mean_method"]
    assert body["correlation"]["caveat"].startswith("Correlation does not")


def test_observations_pagination_and_filters(client):
    first = client.get("/api/observations?page=1&page_size=10").json()
    assert first["page_size"] == 10
    assert len(first["rows"]) == 10
    assert first["total"] == 2484

    kurla = client.get("/api/observations?search=Kurla").json()
    assert kurla["total"] == 92
    assert all(r["station"] == "Kurla" for r in kurla["rows"])

    poor = client.get("/api/observations?aqi_category=Poor").json()
    assert all(r["aqi_category"] == "Poor" for r in poor["rows"])


def test_observations_sorting(client):
    asc = client.get("/api/observations?sort_by=AQI_value&sort_dir=asc&page_size=5").json()["rows"]
    desc = client.get("/api/observations?sort_by=AQI_value&sort_dir=desc&page_size=5").json()["rows"]
    assert asc[0]["aqi"] <= asc[-1]["aqi"]
    assert desc[0]["aqi"] >= desc[-1]["aqi"]


def test_observations_export_csv(client):
    r = client.get("/api/observations/export?start=2023-12-01&end=2023-12-02")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("Line / ID,Line,City,Station name")
    assert len(lines) == 1 + 2 * 27  # two dates x 27 stations


def test_data_quality_reports_gaps_not_zeros(client):
    body = client.get("/api/data-quality").json()
    assert body["total_records"] == 2484
    assert body["unique_stations"] == 27
    assert body["duplicate_records"] == 0
    assert body["valid_coordinates"] == 2484
    assert body["missing_total"] == 0


def test_stations_latest_one_row_per_station(client):
    body = client.get("/api/stations/latest").json()
    assert body["count"] == 27
    ids = [s["id"] for s in body["stations"]]
    assert len(ids) == len(set(ids))


def test_model_info_and_metrics(client):
    info = client.get("/api/model/info").json()
    assert info["algorithm"] == "RandomForestRegressor"
    assert len(info["features"]) == 14
    assert "AQI_value" not in info["features"]  # target is never an input
    assert info["leakage_warning"]

    metrics = client.get("/api/model/metrics").json()
    assert metrics["model_name"] == "Random Forest"
    best = metrics["comparison"][0]
    assert 0.99 < best["r2"] <= 1.0
    assert len(metrics["feature_importance"]) == 14
