"""Single-row inference with the saved pipeline.

Feature order comes from the model metadata, the scaler is the one fitted at
training time, and the encodings use the training vocabularies.

Feature construction is shared by every caller (single prediction, prediction
of a recorded observation, in-sample residual sweep) so the app can never
drift from the notebook's pipeline.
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

from ml.model_loader import ModelBundle, load_bundle  # noqa: E402
from services.datastore import AQI_COLORS, get_store  # noqa: E402

log = logging.getLogger("aerosense.predict")

BAND_COLORS = AQI_COLORS
LAG_NOTE = ("trailing mean of up to 3 recorded AQI values strictly before this date "
            "(the notebook's rolling feature, rebuilt without the current row)")


class PredictionError(ValueError):
    """Raised for a request the model cannot answer."""


class ObservationNotFound(PredictionError):
    """No recorded observation exists for that station and date."""


def _station_meta(store, station: str) -> dict:
    meta = next((s for s in store.stations if s["name"] == station), None)
    if meta is None:
        raise PredictionError(f"unknown station '{station}'. Pick one from /api/stations.")
    return meta


def _history(store, station: str, day: str, keep: int = 3) -> dict:
    """Trailing means over up to three observations strictly before ``day``."""
    sub = store.df[(store.df["Station_name"] == station) & (store.df["_date"] < pd.Timestamp(day))]
    sub = sub.sort_values("Timestamp_IST").tail(keep)
    return {
        "n": int(len(sub)),
        "aqi_rolling_3": round(float(sub["AQI_value"].mean()), 2) if len(sub) else None,
        "pm25_rolling_3": round(float(sub["PM25"].mean()), 2) if len(sub) else None,
    }


def build_feature_row(store, bundle: ModelBundle, station: str, day: str,
                      values: dict, hour: int | None = None) -> tuple[dict, dict]:
    """Build the model's 14 inputs for one station/date.

    ``values`` must carry PM25, PM10, NO2, SO2 and Noise_Level_dBA.
    Lag features are derived from recorded history; when a caller supplies
    them explicitly they are used and flagged.
    """
    if station not in bundle.encoders["Station"].classes_:
        raise PredictionError(f"unknown station '{station}'. Pick one from /api/stations.")

    meta = _station_meta(store, station)
    history = _history(store, station, day)
    derived: dict[str, str] = {}

    aqi_rolling = values.get("AQI_rolling_3")
    if aqi_rolling is None:
        aqi_rolling = history["aqi_rolling_3"]
        derived["AQI_rolling_3"] = LAG_NOTE
    if aqi_rolling is None:
        raise PredictionError(
            "This model needs AQI_rolling_3 (the trailing 3-observation mean AQI) as an "
            "input. No earlier observations exist for this station and date, so supply "
            "aqi_rolling_3 explicitly."
        )

    pm25_rolling = values.get("PM25_rolling_3")
    if pm25_rolling is None:
        pm25_rolling = history["pm25_rolling_3"]
        derived["PM25_rolling_3"] = ("trailing mean of up to 3 recorded PM2.5 values before "
                                     "this date" if pm25_rolling is not None
                                     else "single supplied PM2.5 value (no earlier history)")

    ts = pd.Timestamp(day)
    if hour is None:
        same_day = store.df[(store.df["Station_name"] == station) & (store.df["_date"] == ts)]
        hour = int(same_day["Timestamp_IST"].dt.hour.iloc[0]) if len(same_day) else 8
        derived["Hour"] = ("reporting hour of the matching observation" if len(same_day)
                           else "default 08:00 IST")

    row = {
        "Latitude": meta["latitude"],
        "Longitude": meta["longitude"],
        "Hour": int(hour),
        "Month": int(ts.month),
        "DayOfWeek": int(ts.day_of_week),
        "PM25": float(values["PM25"]),
        "PM10": float(values["PM10"]),
        "NO2": float(values["NO2"]),
        "SO2": float(values["SO2"]),
        "Noise_Level_dBA": float(values["Noise_Level_dBA"]),
        "Line_encoded": int(bundle.encoders["Line"].transform([meta["line"]])[0]),
        "Station_encoded": int(bundle.encoders["Station"].transform([station])[0]),
        "AQI_rolling_3": float(aqi_rolling),
        "PM25_rolling_3": float(pm25_rolling),
    }
    derived.setdefault("Latitude", "station coordinates from the dataset")
    derived.setdefault("Longitude", "station coordinates from the dataset")
    derived.setdefault("Line_encoded", "label encoder fitted at training time")
    derived.setdefault("Station_encoded", "label encoder fitted at training time")
    derived.setdefault("Month", "derived from the supplied date")
    derived.setdefault("DayOfWeek", "derived from the supplied date")

    missing = [f for f in bundle.features if f not in row]
    if missing:
        raise PredictionError(f"feature vector incomplete: {missing}")
    return row, derived


def _predict_rows(bundle: ModelBundle, rows: list[dict]) -> np.ndarray:
    X = pd.DataFrame([[r[f] for f in bundle.features] for r in rows], columns=bundle.features)
    return bundle.model.predict(bundle.scaler.transform(X))


def _warnings(bundle: ModelBundle) -> list[str]:
    top = [f["feature"] for f in bundle.metrics.get("feature_importance", [])[:3]]
    return [
        "This model consumes AQI_rolling_3, a trailing mean of AQI itself"
        + (" (one of its strongest inputs)" if "AQI_rolling_3" in top else "")
        + ". The prediction is therefore anchored to recent AQI and is an estimate of the "
          "current index, not evidence of forecasting skill."
    ]


def predict(payload: dict, bundle: ModelBundle | None = None) -> dict:
    """Free-input prediction: caller supplies the pollutant concentrations."""
    bundle = bundle or load_bundle()
    store = get_store()
    station, day = payload["station"], payload["date"]

    values = {
        "PM25": payload["pm25"], "PM10": payload["pm10"],
        "NO2": payload["no2"], "SO2": payload["so2"],
        "Noise_Level_dBA": payload["noise_dba"],
        "AQI_rolling_3": payload.get("aqi_rolling_3"),
        "PM25_rolling_3": payload.get("pm25_rolling_3"),
    }
    row, derived = build_feature_row(store, bundle, station, day, values, payload.get("hour"))

    value = max(0.0, round(float(_predict_rows(bundle, [row])[0]), 1))
    category = aqi_to_category(value)

    warnings = _warnings(bundle)
    if payload.get("aqi_rolling_3") is not None:
        warnings.append("AQI_rolling_3 was supplied by the caller rather than derived "
                        "from recorded history.")

    truth = None
    exact = store.df[(store.df["Station_name"] == station) & (store.df["_date"] == pd.Timestamp(day))]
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


def predict_observation(station: str, day: str, bundle: ModelBundle | None = None) -> dict:
    """Predict a reading that exists in the dataset, and score it against the record."""
    bundle = bundle or load_bundle()
    store = get_store()

    rows = store.df[(store.df["Station_name"] == station) & (store.df["_date"] == pd.Timestamp(day))]
    if rows.empty:
        raise ObservationNotFound(
            f"No observation recorded for {station} on {day}. "
            "Pick a date from that station's history (2023-10-01 to 2023-12-31)."
        )
    obs = rows.iloc[0]

    values = {
        "PM25": float(obs["PM25"]), "PM10": float(obs["PM10"]),
        "NO2": float(obs["NO2"]), "SO2": float(obs["SO2"]),
        "Noise_Level_dBA": float(obs["Noise_Level_dBA"]),
    }
    feature_row, derived = build_feature_row(store, bundle, station, day, values,
                                             hour=int(obs["Timestamp_IST"].hour))
    predicted = max(0.0, round(float(_predict_rows(bundle, [feature_row])[0]), 1))
    actual = int(obs["AQI_value"])
    category = aqi_to_category(predicted)

    return {
        "station": station,
        "station_id": obs["Line_ID"],
        "line": obs["Line"],
        "date": day,
        "observation": {
            "timestamp": obs["Timestamp_IST"].isoformat(),
            "aqi": actual,
            "aqi_category": obs["AQI_category"],
            "aqi_color": BAND_COLORS.get(obs["AQI_category"], "Grey"),
            "pm25": round(float(obs["PM25"]), 1),
            "pm10": round(float(obs["PM10"]), 1),
            "no2": round(float(obs["NO2"]), 1),
            "so2": round(float(obs["SO2"]), 1),
            "noise": round(float(obs["Noise_Level_dBA"]), 1),
            "noise_category": obs["Noise_Category"],
        },
        "predicted_aqi": predicted,
        "predicted_category": category,
        "predicted_color": BAND_COLORS.get(category, "Grey"),
        "absolute_error": round(abs(predicted - actual), 1),
        "signed_error": round(predicted - actual, 1),
        "model_name": bundle.name,
        "algorithm": bundle.algorithm,
        "model_version": bundle.meta.get("trained_at", "unknown"),
        "predicted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in feature_row.items()},
        "derived_inputs": derived,
        "task": "estimation",
        "task_note": ("The model estimates the AQI of the same day from that day's recorded "
                      "pollutant and noise readings. It was neither trained nor validated to "
                      "predict future days, so no forecast horizon is offered."),
        "warnings": _warnings(bundle),
    }


def estimate_observation(station_id: str, day: str, bundle: ModelBundle | None = None) -> dict:
    """Estimate AQI for a recorded observation, addressed by station identity.

    Identified by ``Line / ID`` so the two Dadar stations stay separate. The
    trained encoder only knows station *names*, so the model itself cannot tell
    W-03 from C-03; that limitation is returned with the result.
    """
    bundle = bundle or load_bundle()
    store = get_store()

    rows = store.df[(store.df["Line_ID"] == station_id) & (store.df["_date"] == pd.Timestamp(day))]
    if rows.empty:
        raise ObservationNotFound(
            f"No observation recorded for station {station_id} on {day}. "
            "Pick a date from that station's history."
        )
    obs = rows.iloc[0]
    station_name = obs["Station_name"]

    values = {
        "PM25": float(obs["PM25"]), "PM10": float(obs["PM10"]),
        "NO2": float(obs["NO2"]), "SO2": float(obs["SO2"]),
        "Noise_Level_dBA": float(obs["Noise_Level_dBA"]),
    }
    feature_row, derived = build_feature_row(store, bundle, station_name, day, values,
                                             hour=int(obs["Timestamp_IST"].hour))
    predicted = max(0.0, round(float(_predict_rows(bundle, [feature_row])[0]), 1))
    actual = int(obs["AQI_value"])
    category = aqi_to_category(predicted)

    warnings = _warnings(bundle)
    shared_name = store.df[store.df["Station_name"] == station_name]["Line_ID"].nunique()
    if shared_name > 1:
        warnings.append(
            f"'{station_name}' exists on more than one line. The trained station encoder was "
            "fitted on names, so the model treats both identities as one station; only the "
            "recorded values below are specific to this Line / ID."
        )

    return {
        "station_id": station_id,
        "station": station_name,
        "line": obs["Line"],
        "date": day,
        "observation": {
            "timestamp": obs["Timestamp_IST"].isoformat(),
            "aqi": actual,
            "aqi_category": obs["AQI_category"],
            "aqi_color": BAND_COLORS.get(obs["AQI_category"], "Grey"),
            "pm25": round(float(obs["PM25"]), 1),
            "pm10": round(float(obs["PM10"]), 1),
            "no2": round(float(obs["NO2"]), 1),
            "so2": round(float(obs["SO2"]), 1),
            "noise": round(float(obs["Noise_Level_dBA"]), 1),
            "noise_category": obs["Noise_Category"],
        },
        "predicted_aqi": predicted,
        "predicted_category": category,
        "predicted_color": BAND_COLORS.get(category, "Grey"),
        "absolute_error": round(abs(predicted - actual), 1),
        "signed_error": round(predicted - actual, 1),
        "model_name": bundle.name,
        "algorithm": bundle.algorithm,
        "model_version": bundle.meta.get("trained_at", "unknown"),
        "predicted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in feature_row.items()},
        "derived_inputs": derived,
        "task": "estimation",
        "task_note": ("The model estimates the AQI of the same day from that day's recorded "
                      "pollutant and noise readings. It was neither trained nor validated to "
                      "predict future days, so no forecast horizon is offered."),
        "warnings": warnings,
    }


def station_residuals(station: str, bundle: ModelBundle | None = None) -> dict:
    """Predicted vs recorded AQI for every observation of one station.

    These rows were part of the model's training data, so the errors below are
    an in-sample fit, not a validation score.
    """
    bundle = bundle or load_bundle()
    store = get_store()

    if station.upper() in set(store.df["Line_ID"].unique()):
        sub = store.df[store.df["Line_ID"] == station.upper()]
    else:
        sub = store.df[store.df["Station_name"] == station]
    sub = sub.sort_values("Timestamp_IST")
    if sub.empty:
        raise PredictionError(f"unknown station '{station}'")

    rows, meta, skipped = [], [], []
    for r in sub.itertuples():
        day = r.Date.date().isoformat()
        values = {"PM25": float(r.PM25), "PM10": float(r.PM10), "NO2": float(r.NO2),
                  "SO2": float(r.SO2), "Noise_Level_dBA": float(r.Noise_Level_dBA)}
        try:
            feature_row, _ = build_feature_row(store, bundle, r.Station_name, day, values,
                                               hour=int(r.Timestamp_IST.hour))
        except PredictionError:
            # The station's first observation has no earlier reading to build the
            # trailing AQI mean from, so the model cannot be run for it.
            skipped.append(day)
            continue
        rows.append(feature_row)
        meta.append((day, int(r.AQI_value), r.AQI_category))

    preds = _predict_rows(bundle, rows)
    points = []
    for (day, actual, category), p in zip(meta, preds):
        points.append({
            "date": day,
            "actual": actual,
            "actual_category": category,
            "predicted": round(float(p), 1),
            "error": round(float(p) - actual, 1),
            "absolute_error": round(abs(float(p) - actual), 1),
        })

    errors = [p["absolute_error"] for p in points]
    signed = [p["error"] for p in points]
    return {
        "station": station,
        "n": len(points),
        "excluded_dates": skipped,
        "points": points,
        "summary": {
            "mae_in_sample": round(float(np.mean(errors)), 2),
            "rmse_in_sample": round(float(np.sqrt(np.mean(np.square(signed)))), 2),
            "max_absolute_error": round(float(np.max(errors)), 1),
            "mean_signed_error": round(float(np.mean(signed)), 2),
        },
        "caveat": ("These are in-sample residuals: the observations were used to fit the "
                   "model, and AQI_rolling_3 carries recent AQI into the inputs. They show "
                   "how closely the model reproduces known rows, not how well it would "
                   "generalise to unseen days."),
    }


def forecast_support(bundle: ModelBundle | None = None) -> dict:
    """Why no forecasting interface is offered, from the model's own metadata."""
    bundle = bundle or load_bundle()
    metrics = bundle.metrics or {}
    return {
        "supported": False,
        "model_task": "regression on same-day readings (nowcast)",
        "target": bundle.meta.get("target"),
        "lagged_aqi_features": bundle.meta.get("lagged_aqi_features", []),
        "split": bundle.meta.get("split", {}),
        "reasons": [
            "The trained model predicts the AQI of the day it is given from that day's "
            "pollutant readings; it has no horizon parameter and no future inputs.",
            "AQI_rolling_3 is a trailing mean of the target itself, so feeding it forward "
            "would be target leakage rather than forecasting.",
            "The only evaluation on record is a random 80/20 hold-out (random_state 42), "
            "not a chronological split, so no lead-time accuracy can be claimed.",
            "With one morning reading per station per day there are no hourly dynamics to "
            "learn, and no day/night noise measurements to model.",
        ],
        "what_would_be_needed": [
            "Retrain without lagged AQI features, using weather and time as inputs.",
            "Validate chronologically (train on earlier dates, test on later ones).",
            "Report MAE per lead time (1-day, 2-day, 3-day) before showing any horizon.",
        ],
    }

