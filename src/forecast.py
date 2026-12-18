"""Next-day AQI forecasting pipeline (experimental).

The saved estimation model (models/best_aqi_model.pkl) is *not* used here: it
consumes same-day pollutant readings plus a trailing AQI mean, so it cannot
produce a genuine next-day forecast. This script fits a separate model whose
features are built only from observations available at the forecast origin.

Split is chronological: train on the earliest dates, validate on the next
block, test on the last block. No shuffling, no leakage across the boundary.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import data_loader, preprocessing  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw", "Mumbai_AQI_Noise_Dataset.csv")
MODELS = os.path.join(ROOT, "models")
REPORTS = os.path.join(ROOT, "reports")

LAGS = [1, 2, 3]
ROLLS = [3, 7]
POLLUTANT_LAGS = ["PM25", "PM10", "NO2", "SO2", "Noise_Level_dBA"]

FEATURE_COLS = (
    [f"aqi_lag{k}" for k in LAGS]
    + [f"aqi_roll{w}" for w in ROLLS]
    + [f"{c.lower()}_lag1" for c in POLLUTANT_LAGS]
    + ["station_encoded", "day_of_week", "month"]
)
TARGET = "AQI_value"


def build_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Lagged features per station, shifted so nothing from day t leaks in."""
    out = []
    for (station, line), g in df.groupby(["Station_name", "Line"], sort=False):
        g = g.sort_values("Date").copy()
        g["station_id"] = g["Line_ID"]
        for k in LAGS:
            g[f"aqi_lag{k}"] = g[TARGET].shift(k)
        for w in ROLLS:
            # rolling window over *past* values only: shift(1) then roll
            g[f"aqi_roll{w}"] = g[TARGET].shift(1).rolling(w, min_periods=w).mean()
        for c in POLLUTANT_LAGS:
            g[f"{c.lower()}_lag1"] = g[c].shift(1)
        g["day_of_week"] = g["Date"].dt.day_of_week
        g["month"] = g["Date"].dt.month
        out.append(g)
    frame = pd.concat(out).sort_values(["Date", "station_id"]).reset_index(drop=True)
    # explicit, stable encoding so inference can reproduce it exactly
    ids = sorted(frame["station_id"].unique().tolist())
    frame["station_encoded"] = frame["station_id"].map({s: i for i, s in enumerate(ids)})
    return frame


def _metrics(y_true, y_pred) -> dict:
    mse = float(mean_squared_error(y_true, y_pred))
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 3),
        "rmse": round(float(np.sqrt(mse)), 3),
        "mse": round(mse, 3),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def main() -> dict:
    os.makedirs(MODELS, exist_ok=True)
    os.makedirs(REPORTS, exist_ok=True)

    raw = data_loader.load_raw(RAW)
    df = data_loader.clean(raw)
    frame = build_frame(df)

    modelable = frame.dropna(subset=FEATURE_COLS + [TARGET]).reset_index(drop=True)
    dates = sorted(modelable["Date"].unique())
    n = len(dates)
    train_end = dates[int(n * 0.70) - 1]
    val_end = dates[int(n * 0.85) - 1]

    train = modelable[modelable["Date"] <= train_end]
    val = modelable[(modelable["Date"] > train_end) & (modelable["Date"] <= val_end)]
    test = modelable[modelable["Date"] > val_end]

    Xtr, ytr = train[FEATURE_COLS], train[TARGET]
    Xv, yv = val[FEATURE_COLS], val[TARGET]
    Xt, yt = test[FEATURE_COLS], test[TARGET]

    model = RandomForestRegressor(n_estimators=300, random_state=42, n_jobs=-1,
                                  min_samples_leaf=2)
    model.fit(Xtr, ytr)

    def score(split_df, X, y):
        pred = model.predict(X)
        return {
            "random_forest": _metrics(y, pred),
            "persistence_baseline": _metrics(y, split_df["aqi_lag1"]),
            "rolling3_baseline": _metrics(y, split_df["aqi_roll3"]),
        }

    results = {
        "validation": score(val, Xv, yv),
        "test": score(test, Xt, yt),
    }

    importance = [{"feature": f, "importance": round(float(v), 4)}
                  for f, v in sorted(zip(FEATURE_COLS, model.feature_importances_),
                                     key=lambda t: t[1], reverse=True)]

    meta = {
        "model_name": "Random Forest (forecast)",
        "algorithm": "RandomForestRegressor",
        "target": TARGET,
        "target_definition": "AQI of day t, predicted from observations up to day t-1",
        "horizon_days": 1,
        "features": FEATURE_COLS,
        "hyperparameters": {"n_estimators": 300, "min_samples_leaf": 2, "random_state": 42},
        "split": {
            "method": "chronological",
            "train": {"from": str(train["Date"].min().date()), "to": str(train["Date"].max().date()),
                      "rows": int(len(train))},
            "validation": {"from": str(val["Date"].min().date()), "to": str(val["Date"].max().date()),
                           "rows": int(len(val))},
            "test": {"from": str(test["Date"].min().date()), "to": str(test["Date"].max().date()),
                     "rows": int(len(test))},
        },
        "station_ids": sorted(frame["station_id"].unique().tolist()),
        "station_encoding": {s: i for i, s in enumerate(sorted(frame["station_id"].unique().tolist()))},
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    joblib.dump(model, os.path.join(MODELS, "forecast_model.pkl"))
    joblib.dump(meta, os.path.join(MODELS, "forecast_meta.pkl"))

    payload = {
        "model_name": meta["model_name"],
        "horizon_days": 1,
        "experimental": True,
        "results": results,
        "feature_importance": importance,
        "split": meta["split"],
        "features": FEATURE_COLS,
        "caveats": [
            "Only 92 daily observations per station, and the test block is 11 days: "
            "the evaluation is thin.",
            "One morning reading per station per day, so no hourly dynamics are modelled.",
            "Features are limited to AQI history and the previous day's pollutant readings; "
            "meteorology (wind, mixing height, humidity) is absent, and it drives Mumbai's "
            "winter inversions.",
            "The forecast is one day ahead only. Nothing here supports 24-72 hour horizons.",
            "Training data covers a single winter quarter; monsoon and summer behaviour is "
            "unobserved.",
        ],
    }
    with open(os.path.join(REPORTS, "forecast_metrics.json"), "w") as f:
        json.dump(payload, f, indent=2)

    print(f"rows usable={len(modelable)} features={len(FEATURE_COLS)}")
    for split in ("validation", "test"):
        r = results[split]
        print(f"  {split:11s} RF MAE={r['random_forest']['mae']:.2f} R2={r['random_forest']['r2']:.3f} | "
              f"persistence MAE={r['persistence_baseline']['mae']:.2f} | "
              f"roll3 MAE={r['rolling3_baseline']['mae']:.2f}")
    return payload


if __name__ == "__main__":
    main()

