"""Train the AeroSense AQI model exactly as notebooks/AQI_NPI.ipynb does.

Same features, same 80/20 split with random_state=42, same StandardScaler,
same four estimators and the same "best by R2" selection. Running this script
regenerates the artifacts in models/ and the metrics in reports/metrics.json.
"""
from __future__ import annotations

import json
import os
import platform
import sys
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import (classification_report, confusion_matrix,
                             mean_absolute_error, mean_squared_error, r2_score)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import data_loader, preprocessing  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw", "Mumbai_AQI_Noise_Dataset.csv")
PROCESSED = os.path.join(ROOT, "data", "processed", "mumbai_aqi_noise_clean.csv")
MODELS = os.path.join(ROOT, "models")
REPORTS = os.path.join(ROOT, "reports")


def main() -> dict:
    os.makedirs(MODELS, exist_ok=True)
    os.makedirs(REPORTS, exist_ok=True)
    os.makedirs(os.path.dirname(PROCESSED), exist_ok=True)

    raw = data_loader.load_raw(RAW)
    df = data_loader.clean(raw)
    df, encoders = preprocessing.build_features(df)
    df.to_csv(PROCESSED, index=False)

    feature_cols = preprocessing.FEATURE_COLS
    X = df[feature_cols]
    y = df[preprocessing.TARGET_COL]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42)
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)

    models = {
        "Random Forest": RandomForestRegressor(
            n_estimators=200, random_state=42, n_jobs=-1),
        "Gradient Boosting": GradientBoostingRegressor(
            n_estimators=200, random_state=42),
        "Linear Regression": LinearRegression(),
    }
    try:
        from xgboost import XGBRegressor
        models["XGBoost"] = XGBRegressor(
            n_estimators=200, random_state=42, verbosity=0)
    except Exception:  # xgboost is optional; the notebook lists it but the app works without it
        pass

    results, preds = [], {}
    for name, model in models.items():
        model.fit(X_train_s, y_train)
        p = model.predict(X_test_s)
        preds[name] = p
        mse = mean_squared_error(y_test, p)
        results.append({
            "model": name,
            "mae": float(mean_absolute_error(y_test, p)),
            "mse": float(mse),
            "rmse": float(np.sqrt(mse)),
            "r2": float(r2_score(y_test, p)),
        })
    results.sort(key=lambda r: r["r2"], reverse=True)
    best_name = results[0]["model"]
    best_model = models[best_name]
    best_preds = preds[best_name]

    y_pred_cat = [preprocessing.aqi_to_category(a) for a in best_preds]
    y_test_cat = [preprocessing.aqi_to_category(a) for a in y_test]
    labels = ["Good", "Moderate", "Poor", "Unhealthy", "Severe", "Hazardous"]
    report = classification_report(y_test_cat, y_pred_cat, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_test_cat, y_pred_cat, labels=labels).tolist()

    importances = []
    if hasattr(best_model, "feature_importances_"):
        imp = pd.Series(best_model.feature_importances_, index=feature_cols)
        importances = [{"feature": k, "importance": float(v)}
                       for k, v in imp.sort_values(ascending=False).items()]

    # Subsample the test set for the frontend's actual-vs-predicted charts.
    rng = np.random.default_rng(42)
    idx = rng.choice(len(best_preds), size=min(300, len(best_preds)), replace=False)
    scatter = [{"actual": float(y_test.iloc[i]), "predicted": float(best_preds[i])}
               for i in sorted(idx)]

    # Persist artifacts, exactly the six files the notebook saves.
    joblib.dump(best_model, os.path.join(MODELS, "best_aqi_model.pkl"))
    joblib.dump(scaler, os.path.join(MODELS, "aqi_scaler.pkl"))
    joblib.dump(encoders["Line"], os.path.join(MODELS, "le_line.pkl"))
    joblib.dump(encoders["Station"], os.path.join(MODELS, "le_station.pkl"))
    joblib.dump(encoders["AQI_category"], os.path.join(MODELS, "le_aqi_cat.pkl"))
    joblib.dump(encoders["Noise_category"], os.path.join(MODELS, "le_noise_cat.pkl"))

    meta = {
        "model_name": best_name,
        "algorithm": type(best_model).__name__,
        "target": preprocessing.TARGET_COL,
        "features": feature_cols,
        "lagged_aqi_features": preprocessing.LAGGED_AQI_FEATURES,
        "medians": encoders["_medians"],
        "classes": {
            "line": list(encoders["Line"].classes_),
            "station": list(encoders["Station"].classes_),
            "aqi_category": list(encoders["AQI_category"].classes_),
            "noise_category": list(encoders["Noise_category"].classes_),
        },
        "hyperparameters": best_model.get_params(),
        "split": {"test_size": 0.2, "random_state": 42,
                  "train_rows": int(len(X_train)), "test_rows": int(len(X_test))},
        "dataset": {
            "rows": int(len(df)),
            "stations": int(df["Station_name"].nunique()),
            "date_min": str(df["Date"].min().date()),
            "date_max": str(df["Date"].max().date()),
        },
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "versions": {"python": platform.python_version(),
                     "scikit_learn": sklearn.__version__},
    }
    joblib.dump(meta, os.path.join(MODELS, "model_meta.pkl"))

    metrics = {
        "model_name": best_name,
        "trained_at": meta["trained_at"],
        "comparison": results,
        "classification": {
            "labels": labels,
            "report": report,
            "confusion_matrix": cm,
            "note": "Categories are derived from predicted and actual AQI values "
                    "with the same rule-based mapping, so they are not an "
                    "independent classifier.",
        },
        "feature_importance": importances,
        "actual_vs_predicted": scatter,
        "dataset": meta["dataset"],
        "split": meta["split"],
        "versions": meta["versions"],
        "leakage_warning": (
            "AQI_rolling_3 is a 3-observation trailing mean of the target and is "
            "part of the trained feature set. It is kept because the model was "
            "trained with it, but it makes the target partly visible to the model, "
            "so the reported R2 is optimistic and must not be read as forecasting skill."
        ),
    }
    with open(os.path.join(REPORTS, "metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)

    print(f"rows={len(df)} features={len(feature_cols)} best={best_name}")
    for r in results:
        print(f"  {r['model']:<18} MAE={r['mae']:.3f} RMSE={r['rmse']:.3f} R2={r['r2']:.6f}")
    print(f"accuracy={report['accuracy']:.4f}")
    return metrics


if __name__ == "__main__":
    main()
