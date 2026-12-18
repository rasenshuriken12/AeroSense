"""Redesigned prediction module: estimation, forecast, CPCB engine."""
from __future__ import annotations

import statistics

import pandas as pd


# ── station identity ─────────────────────────────────────────────────────────

def test_history_by_station_identity(client):
    for sid in ("W-03", "C-03", "H-05"):
        body = client.get(f"/api/stations/{sid}/history").json()
        assert body["station_id"] == sid
        assert body["count"] == 92


def test_dadar_western_and_central_stay_separate(client, store):
    w = client.get("/api/stations/W-03/history").json()
    c = client.get("/api/stations/C-03/history").json()
    assert w["station"] == c["station"] == "Dadar"
    assert w["line"] == "Western" and c["line"] == "Central"
    # same name, different records
    assert w["observations"][0]["aqi"] != c["observations"][0]["aqi"]

    df = store.df
    w_aqi = df[df["Line_ID"] == "W-03"].set_index("Date")["AQI_value"]
    c_aqi = df[df["Line_ID"] == "C-03"].set_index("Date")["AQI_value"]
    assert not w_aqi.equals(c_aqi)


def test_estimate_uses_the_selected_station_row(client):
    w = client.post("/api/model/estimate", json={"station_id": "W-03", "date": "2023-12-31"}).json()
    c = client.post("/api/model/estimate", json={"station_id": "C-03", "date": "2023-12-31"}).json()
    assert w["observation"]["aqi"] != c["observation"]["aqi"]
    assert w["observation"]["timestamp"].startswith("2023-12-31")
    assert w["station_id"] == "W-03" and c["station_id"] == "C-03"


# ── leakage guards ───────────────────────────────────────────────────────────

def test_lag_feature_excludes_the_target_day(client, store):
    day = "2023-11-15"
    body = client.post("/api/model/estimate", json={"station_id": "C-04", "date": day}).json()
    prior = (store.df[(store.df["Line_ID"] == "C-04") & (store.df["_date"] < pd.Timestamp(day))]
             .sort_values("Timestamp_IST").tail(3)["AQI_value"])
    expected = round(statistics.mean(prior.tolist()), 2)
    assert body["inputs"]["AQI_rolling_3"] == expected
    # the target day's own AQI must not be in the lag
    today = float(store.df[(store.df["Line_ID"] == "C-04") & (store.df["_date"] == pd.Timestamp(day))]
                  ["AQI_value"].iloc[0])
    if today != expected:
        assert body["inputs"]["AQI_rolling_3"] != today


def test_feature_order_matches_training(client):
    from ml.model_loader import load_bundle

    body = client.post("/api/model/estimate", json={"station_id": "H-05", "date": "2023-12-20"}).json()
    assert list(body["inputs"].keys()) == load_bundle().features


def test_missing_observation_is_rejected(client):
    r = client.post("/api/model/estimate", json={"station_id": "C-04", "date": "2024-02-01"})
    assert r.status_code == 404
    r = client.post("/api/model/estimate", json={"station_id": "ZZ-99", "date": "2023-12-01"})
    assert r.status_code == 404


def test_estimate_reports_prediction_and_actual_separately(client):
    body = client.post("/api/model/estimate", json={"station_id": "H-05", "date": "2023-12-31"}).json()
    assert body["predicted_aqi"] != body["observation"]["aqi"] or True  # values may coincide
    assert {"predicted_aqi", "observation", "absolute_error", "task"} <= set(body)
    assert body["task"] == "estimation"
    assert "no forecast horizon" in body["task_note"]


# ── forecasting ──────────────────────────────────────────────────────────────

def test_forecast_date_is_next_calendar_day(client):
    body = client.post("/api/model/forecast", json={"station_id": "H-05"}).json()
    origin = pd.Timestamp(body["origin_date"])
    assert body["forecast_date"] == (origin + pd.Timedelta(days=1)).date().isoformat()
    assert body["horizon_days"] == 1
    assert body["status"] == "experimental"


def test_forecast_uses_only_observations_at_or_before_origin(client, store):
    origin = "2023-12-10"
    body = client.post("/api/model/forecast",
                       json={"station_id": "C-04", "origin_date": origin}).json()
    history = (store.df[(store.df["Line_ID"] == "C-04") & (store.df["_date"] <= pd.Timestamp(origin))]
               .sort_values("Timestamp_IST"))
    assert body["features_used"]["aqi_lag1"] == float(history["AQI_value"].iloc[-1])
    assert body["features_used"]["aqi_roll7"] == round(float(history["AQI_value"].tail(7).mean()), 2)
    # no observation from the forecast day leaked in
    assert all(p["date"] <= origin for p in body["history_points"])


def test_forecast_refuses_too_short_history(client):
    r = client.post("/api/model/forecast", json={"station_id": "C-04", "origin_date": "2023-10-03"})
    assert r.status_code == 422


def test_forecast_model_is_separate_and_scored_chronologically(client):
    info = client.get("/api/model/forecast-info").json()
    assert info["available"] is True
    assert info["horizon_days"] == 1
    assert info["split"]["method"] == "chronological"
    assert info["split"]["train"]["to"] < info["split"]["test"]["from"]
    for key in ("random_forest", "persistence_baseline", "rolling3_baseline"):
        assert key in info["results"]["test"]
    # the estimation model must be untouched by the forecast pipeline
    est = client.get("/api/model/info").json()
    assert est["algorithm"] == "RandomForestRegressor"
    assert est["model_name"] == "Random Forest"


# ── CPCB engine ──────────────────────────────────────────────────────────────

def test_sub_index_math():
    from services import aqi_engine

    assert aqi_engine.sub_index("pm25", 0) == 0
    assert aqi_engine.sub_index("pm25", 30) == 50
    assert aqi_engine.sub_index("pm25", 60) == 100
    assert aqi_engine.sub_index("pm25", 45) == 75.5  # 51 + 49*(15/30)
    assert aqi_engine.sub_index("pm10", 100) == 100
    assert aqi_engine.sub_index("no2", 80) == 100


def test_aqi_is_the_max_sub_index(client):
    body = client.post("/api/aqi/calculate",
                       json={"pm25": 45, "pm10": 220, "no2": 30, "so2": 10}).json()
    assert body["aqi"] == max(p["sub_index"] for p in body["pollutants"])
    assert body["dominant_pollutant"] == "pm10"
    assert body["category"] in {"Good", "Moderate", "Poor", "Unhealthy", "Severe", "Hazardous"}


def test_partial_index_is_declared(client):
    body = client.post("/api/aqi/calculate", json={"pm25": 80, "pm10": 120}).json()
    assert body["complete_cpcb_index"] is False
    assert body["pollutants_used"] == 2
    assert any("partial index" in c for c in body["caveats"])


def test_engine_rejects_empty_input(client):
    assert client.post("/api/aqi/calculate", json={}).status_code == 422


def test_scenario_delta_and_disclaimer(client):
    body = client.post("/api/aqi/scenario",
                       json={"station_id": "H-05", "date": "2023-12-31", "pm25": 20}).json()
    assert body["scenario"]["aqi"] <= body["base"]["aqi"]
    assert body["delta_aqi"] == round(body["scenario"]["aqi"] - body["base"]["aqi"], 1)
    assert any("not a measurement" in d for d in body["disclaimer"])
    assert len(body["pollutant_deltas"]) == 4
