"""Prediction contract, including the leakage guard."""
from __future__ import annotations

PAYLOAD = {
    "station": "Kurla", "date": "2023-12-31",
    "pm25": 88.4, "pm10": 214.6, "no2": 71.3, "so2": 19.8, "noise_dba": 76.2,
}


def test_predict_returns_value_category_and_ground_truth(client):
    r = client.post("/api/predict", json=PAYLOAD)
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["predicted_aqi"] <= 500
    assert body["predicted_category"] in {"Good", "Moderate", "Poor", "Unhealthy", "Severe", "Hazardous"}
    assert body["model_name"] == "Random Forest"
    # a recorded observation exists for that station and date
    assert body["ground_truth"] is not None
    assert abs(body["ground_truth"]["difference"]) < 60
    # lag features were derived from history, and that is disclosed
    assert "AQI_rolling_3" in body["derived_inputs"]
    assert any("AQI_rolling_3" in w for w in body["warnings"])


def test_predict_rejects_unknown_station(client):
    bad = dict(PAYLOAD, station="Atlantis")
    r = client.post("/api/predict", json=bad)
    assert r.status_code == 422
    assert "unknown station" in r.json()["detail"]


def test_predict_rejects_impossible_concentrations(client):
    bad = dict(PAYLOAD, pm25=-5)
    assert client.post("/api/predict", json=bad).status_code == 422
    bad = dict(PAYLOAD, noise_dba=300)
    assert client.post("/api/predict", json=bad).status_code == 422


def test_predict_requires_lag_input_without_history(client):
    """Before the first observation of a station there is no history to derive the lag from."""
    payload = dict(PAYLOAD, date="2023-01-01", station="Churchgate")
    r = client.post("/api/predict", json=payload)
    assert r.status_code == 422
    assert "AQI_rolling_3" in r.json()["detail"]


def test_history_records_predictions(client):
    client.post("/api/predict", json=PAYLOAD)
    body = client.get("/api/predictions/history?limit=5").json()
    assert body["count"] >= 1
    assert body["predictions"][0]["station"] == "Kurla"


# ── redesigned workflow: predict a recorded observation ──────────────────────

def test_station_history_drives_the_date_selector(client):
    body = client.get("/api/stations/Kurla/history").json()
    assert body["count"] == 92
    assert body["date_min"] == "2023-10-01" and body["date_max"] == "2023-12-31"
    assert body["observation_hours"] == [7]
    # the first day has no earlier reading, so the model cannot run on it
    assert body["observations"][0]["predictable"] is False
    assert all(o["predictable"] for o in body["observations"][1:])
    assert client.get("/api/stations/Atlantis/history").status_code == 404


def test_predict_recorded_observation_scores_against_record(client):
    r = client.post("/api/model/predict-observation",
                    json={"station": "Mulund", "date": "2023-12-31"})
    assert r.status_code == 200
    body = r.json()
    assert body["task"] == "estimation"
    assert body["observation"]["aqi"] > 0
    assert body["absolute_error"] == round(abs(body["predicted_aqi"] - body["observation"]["aqi"]), 1)
    assert body["observation"]["pm25"] > 0  # values come from the dataset, not the caller
    assert "no forecast horizon" in body["task_note"].lower() or "forecast" in body["task_note"].lower()


def test_predict_observation_rejects_missing_date(client):
    r = client.post("/api/model/predict-observation",
                    json={"station": "Kurla", "date": "2024-01-05"})
    assert r.status_code == 404
    assert "No observation recorded" in r.json()["detail"]


def test_predict_observation_rejects_first_day(client):
    r = client.post("/api/model/predict-observation",
                    json={"station": "Kurla", "date": "2023-10-01"})
    assert r.status_code == 422


def test_residuals_are_in_sample_and_labelled(client):
    body = client.get("/api/model/residuals?station=Kurla").json()
    assert body["n"] == 91
    assert body["excluded_dates"] == ["2023-10-01"]
    assert body["summary"]["mae_in_sample"] >= 0
    assert "in-sample" in body["caveat"]
    assert len(body["points"]) == 91


def test_forecast_interface_is_declared_unsupported(client):
    body = client.get("/api/model/forecast-support").json()
    assert body["supported"] is False
    assert body["model_task"].startswith("regression on same-day readings")
    assert len(body["reasons"]) >= 3
    assert any("chronological" in r for r in body["reasons"])
