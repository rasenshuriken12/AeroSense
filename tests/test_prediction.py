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
