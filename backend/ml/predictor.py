"""Single-row inference with the saved pipeline.

Feature order comes from the model metadata, the scaler is the one fitted at
training time, and the encodings use the training vocabularies.
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# The AQI category mapping lives with the training code; import it from there
# so the app and the notebook can never disagree about the bands.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.preprocessing import aqi_to_category  # noqa: E402

from ml.model_loader import ModelBundle, load_bundle
from services.datastore import AQI_COLORS, get_store

log = logging.getLogger("aerosense.predict")

BAND_COLORS = AQI_COLORS


class PredictionError(ValueError):
    pass


def _history_means(store, station: str, day: str) -> dict:
    """Trailing means of up to 3 earlier observations for the station."""
    df = store.df
    sub = df[(df["Station_name"] == station) & (df["_date"] < pd.Timestamp(day))]
    sub = sub.sort_values("Timestamp_IST").tail(3)
    out = {"aqi_rolling_3": None, "pm25_rolling_3": None, "n_history": int(len(sub))}
    if len(sub):
        out["aqi_rolling_3"] = round(float(sub["AQI_value"].mean()), 2)
        out["pm25_rolling_3"] = round(float(sub["PM25"].mean()), 2)
    return out


def predict(payload: dict, bundle: ModelBundle | None = None) -> dict:
    bundle = bundle or load_bundle()
    store = get_store()

    station = payload["station"]
    day = payload["date"]
    if station not in bundle.encoders["Station"].classes_:
        raise PredictionError(f"unknown station '{station}'. Pick one from /api/stations.")

    station_meta = next((s for s in store.stations if s["name"] == station), None)
    if station_meta is None:
        raise PredictionError(f"station '{station}' has no coordinates in the dataset.")

    history = _history_means(store, station, day)
    derived, warnings = {}, []

    aqi_rolling = payload.get("aqi_rolling_3")
    if aqi_rolling is None:
        aqi_rolling = history["aqi_rolling_3"]
        derived["AQI_rolling_3"] = "trailing mean of the last 3 recorded AQI values before this date"
    if aqi_rolling is None:
        raise PredictionError(
            "This model needs AQI_rolling_3 (the trailing 3-observation mean AQI) as an "
            "input. No earlier observations exist for this station and date, so supply "
            "aqi_rolling_3 explicitly."
        )
    if payload.get("aqi_rolling_3") is not None:
        warnings.append("AQI_rolling_3 was supplied by the caller rather than derived from recorded history.")

    pm25_rolling = payload.get("pm25_rolling_3")
    if pm25_rolling is None:
        pm25_rolling = history["pm25_rolling_3"] if history["pm25_rolling_3"] is not None else payload["pm25"]
        derived["PM25_rolling_3"] = ("trailing mean of the last 3 recorded PM2.5 values"
                                     if history["pm25_rolling_3"] is not None
                                     else "single supplied PM2.5 value (no earlier history)")

    ts = pd.Timestamp(day)
    hour = payload.get("hour")
    if hour is None:
        same_day = store.df[(store.df["Station_name"] == station) & (store.df["_date"] == ts)]
        hour = int(same_day["Timestamp_IST"].dt.hour.iloc[0]) if len(same_day) else 8
        derived["Hour"] = "reporting hour of the matching observation" if len(same_day) else "default 08:00 IST"

    row = {
        "Latitude": station_meta["latitude"],
        "Longitude": station_meta["longitude"],
        "Hour": int(hour),
        "Month": int(ts.month),
        "DayOfWeek": int(ts.day_of_week),
        "PM25": float(payload["pm25"]),
        "PM10": float(payload["pm10"]),
        "NO2": float(payload["no2"]),
        "SO2": float(payload["so2"]),
        "Noise_Level_dBA": float(payload["noise_dba"]),
        "Line_encoded": int(bundle.encoders["Line"].transform([station_meta["line"]])[0]),
        "Station_encoded": int(bundle.encoders["Station"].transform([station])[0]),
        "AQI_rolling_3": float(aqi_rolling),
        "PM25_rolling_3": float(pm25_rolling),
    }
    derived["Latitude"] = derived["Longitude"] = "station coordinates from the dataset"
    derived["Line_encoded"] = derived["Station_encoded"] = "label encoders fitted at training time"
    derived["Month"] = derived["DayOfWeek"] = "derived from the supplied date"

    missing = [f for f in bundle.features if f not in row]
    if missing:
        raise PredictionError(f"feature vector incomplete: {missing}")

    X = pd.DataFrame([[row[f] for f in bundle.features]], columns=bundle.features)
    Xs = bundle.scaler.transform(X)
    value = float(bundle.model.predict(Xs)[0])
    value = max(0.0, round(value, 1))

    category = aqi_to_category(value)

    truth = None
    exact = store.df[(store.df["Station_name"] == station) & (store.df["_date"] == ts)]
    if len(exact):
        actual = float(exact["AQI_value"].iloc[0])
        truth = {
            "aqi": int(actual),
            "category": exact["AQI_category"].iloc[0],
            "timestamp": exact["Timestamp_IST"].iloc[0].isoformat(),
            "difference": round(value - actual, 1),
        }

    top = [f["feature"] for f in bundle.metrics.get("feature_importance", [])[:3]]
    explanation = (
        f"{bundle.algorithm} estimate of the AQI recorded at {station} on {day}. "
        f"The model combines {len(bundle.features)} inputs; the three it relies on most "
        f"are {', '.join(top) if top else 'not reported'}. "
        "This is a nowcast of an index from concurrent pollutant readings, not a forecast "
        "of future AQI."
    )
    # The trained feature set contains a trailing mean of the target. That is a
    # property of the model, not of this request, so the caveat is always attached.
    warnings.append(
        "This model consumes AQI_rolling_3, a trailing mean of AQI itself"
        + (" (one of its strongest inputs)" if "AQI_rolling_3" in top else "")
        + ". The prediction is therefore anchored to recent AQI and is an estimate of the "
          "current index, not evidence of forecasting skill."
    )

    return {
        "predicted_aqi": value,
        "predicted_category": category,
        "predicted_color": BAND_COLORS.get(category, "Grey"),
        "model_name": bundle.name,
        "model_version": bundle.meta.get("trained_at", "unknown"),
        "predicted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()},
        "derived_inputs": derived,
        "ground_truth": truth,
        "explanation": explanation,
        "warnings": warnings,
    }
