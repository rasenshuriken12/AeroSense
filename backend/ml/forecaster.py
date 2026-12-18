"""Next-day AQI forecaster.

Separate from the estimation model on purpose. Features are built only from
observations at or before the forecast origin, so nothing from the forecast day
enters the input vector.
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta
from functools import lru_cache

import joblib
import pandas as pd

from services.datastore import AQI_COLORS, get_store
from utils import config

log = logging.getLogger("aerosense.forecast")

MIN_HISTORY = 7  # roll7 needs seven prior observations


class ForecastUnavailable(RuntimeError):
    pass


class ForecastError(ValueError):
    pass


@lru_cache(maxsize=1)
def load_forecaster() -> tuple[object, dict, dict]:
    model_path = config.MODELS_DIR / "forecast_model.pkl"
    meta_path = config.MODELS_DIR / "forecast_meta.pkl"
    if not model_path.exists() or not meta_path.exists():
        raise ForecastUnavailable(
            "forecast artifacts missing. Run `python src/forecast.py` once to build them."
        )
    metrics = {}
    if config.FORECAST_METRICS_PATH.exists():
        with open(config.FORECAST_METRICS_PATH) as f:
            metrics = json.load(f)
    return joblib.load(model_path), joblib.load(meta_path), metrics


def _history(store, station_id: str, origin: pd.Timestamp) -> pd.DataFrame:
    df = store.df
    sub = df[(df["Line_ID"] == station_id) & (df["_date"] <= origin)].sort_values("_date")
    if sub.empty:
        raise ForecastError(f"no observations for station {station_id} on or before {origin.date()}")
    return sub


def build_features(store, meta: dict, station_id: str, origin: pd.Timestamp) -> tuple[dict, pd.DataFrame]:
    """Feature row for forecasting the day after ``origin``."""
    sub = _history(store, station_id, origin)
    if len(sub) < MIN_HISTORY:
        raise ForecastError(
            f"{station_id} has only {len(sub)} observations up to {origin.date()}; "
            f"{MIN_HISTORY} are required to build the rolling features."
        )
    aqi = sub["AQI_value"].to_numpy(dtype=float)
    last = sub.iloc[-1]
    forecast_date = origin + timedelta(days=1)

    row = {
        "aqi_lag1": float(aqi[-1]),
        "aqi_lag2": float(aqi[-2]),
        "aqi_lag3": float(aqi[-3]),
        "aqi_roll3": float(aqi[-3:].mean()),
        "aqi_roll7": float(aqi[-7:].mean()),
        "pm25_lag1": float(last["PM25"]),
        "pm10_lag1": float(last["PM10"]),
        "no2_lag1": float(last["NO2"]),
        "so2_lag1": float(last["SO2"]),
        "noise_level_dba_lag1": float(last["Noise_Level_dBA"]),
        "station_encoded": int(meta["station_encoding"][station_id]),
        "day_of_week": int(forecast_date.day_of_week),
        "month": int(forecast_date.month),
    }
    return row, sub


def forecast_next_day(station_id: str, origin_date: str | None = None) -> dict:
    from src.preprocessing import aqi_to_category

    model, meta, metrics = load_forecaster()
    store = get_store()

    df = store.df[store.df["Line_ID"] == station_id]
    if df.empty:
        raise ForecastError(f"unknown station identity '{station_id}'")

    if origin_date:
        origin = pd.Timestamp(origin_date)
        if origin > store.df["_date"].max():
            raise ForecastError("origin date is after the last observation in the dataset")
    else:
        origin = df["_date"].max()

    row, history = build_features(store, meta, station_id, origin)
    missing = [f for f in meta["features"] if f not in row]
    if missing:
        raise ForecastError(f"feature vector incomplete: {missing}")

    X = pd.DataFrame([[row[f] for f in meta["features"]]], columns=meta["features"])
    predicted = max(0.0, round(float(model.predict(X)[0]), 1))
    category = aqi_to_category(predicted)

    forecast_date = origin + timedelta(days=1)
    last_obs = history.iloc[-1]
    recent = history.tail(30)

    split = meta["split"]
    results = (metrics or {}).get("results", {})
    test_rf = results.get("test", {}).get("random_forest")
    test_persist = results.get("test", {}).get("persistence_baseline")

    return {
        "station_id": station_id,
        "station": last_obs["Station_name"],
        "line": last_obs["Line"],
        "forecast_date": forecast_date.date().isoformat(),
        "origin_date": origin.date().isoformat(),
        "origin_observation": {
            "timestamp": last_obs["Timestamp_IST"].isoformat(),
            "aqi": int(last_obs["AQI_value"]),
            "aqi_category": last_obs["AQI_category"],
            "aqi_color": AQI_COLORS.get(last_obs["AQI_category"], "Grey"),
            "pm25": round(float(last_obs["PM25"]), 1),
            "pm10": round(float(last_obs["PM10"]), 1),
            "no2": round(float(last_obs["NO2"]), 1),
            "so2": round(float(last_obs["SO2"]), 1),
            "noise": round(float(last_obs["Noise_Level_dBA"]), 1),
        },
        "predicted_aqi": predicted,
        "predicted_category": category,
        "predicted_color": AQI_COLORS.get(category, "Grey"),
        "horizon_days": meta["horizon_days"],
        "features_used": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()},
        "history_points": [
            {"date": r.Date.date().isoformat(), "aqi": int(r.AQI_value)}
            for r in recent.itertuples()
        ],
        "persistence_benchmark": {
            "value": int(last_obs["AQI_value"]),
            "label": "previous-day AQI (naive persistence)",
        },
        "model": {
            "name": meta["model_name"],
            "algorithm": meta["algorithm"],
            "target_definition": meta["target_definition"],
            "trained_at": meta["trained_at"],
            "split": split,
        },
        "evaluation": {
            "validation": results.get("validation"),
            "test": results.get("test"),
            "note": (
                "Chronological split: the model is fitted on the earliest dates and scored on "
                "later ones it never saw. On the test block the forecaster did not beat the "
                "previous-day baseline, so this output is experimental."
            ) if (test_rf and test_persist and test_rf["mae"] > test_persist["mae"]) else (
                "Chronological split: the model is fitted on the earliest dates and scored on "
                "later ones it never saw."
            ),
        },
        "status": "experimental",
        "caveats": (metrics or {}).get("caveats", []) + [
            f"This is a 1-day-ahead forecast. The dataset has no hourly series, so no "
            f"24-72 hour horizon is offered.",
            f"Only {len(history)} observations precede the forecast origin for this station.",
        ],
    }


def forecast_summary() -> dict:
    """Model card for the About Model page."""
    try:
        _, meta, metrics = load_forecaster()
    except ForecastUnavailable as exc:
        return {"available": False, "reason": str(exc)}
    return {
        "available": True,
        "model_name": meta["model_name"],
        "algorithm": meta["algorithm"],
        "target": meta["target"],
        "target_definition": meta["target_definition"],
        "horizon_days": meta["horizon_days"],
        "features": meta["features"],
        "hyperparameters": meta["hyperparameters"],
        "split": meta["split"],
        "trained_at": meta["trained_at"],
        "results": (metrics or {}).get("results", {}),
        "feature_importance": (metrics or {}).get("feature_importance", []),
        "caveats": (metrics or {}).get("caveats", []),
        "experimental": True,
    }

