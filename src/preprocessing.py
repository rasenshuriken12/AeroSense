"""Feature engineering for the AQI model.

Mirrors section 5-6 of notebooks/AQI_NPI.ipynb: label encoders for Line,
Station and the two category columns, then per-station rolling means of AQI
and PM2.5, then median imputation of the model features.
"""
from __future__ import annotations

import pandas as pd
from sklearn.preprocessing import LabelEncoder

FEATURE_COLS = [
    "Latitude", "Longitude", "Hour", "Month", "DayOfWeek",
    "PM25", "PM10", "NO2", "SO2",
    "Noise_Level_dBA", "Line_encoded", "Station_encoded",
    "AQI_rolling_3", "PM25_rolling_3",
]
TARGET_COL = "AQI_value"

# Features the model consumes that are derived from earlier AQI readings.
# They are legitimate model inputs but they make the target partly visible,
# so the API labels them clearly and the About Model page documents it.
LAGGED_AQI_FEATURES = ["AQI_rolling_3"]

AQI_BANDS = [
    (50, "Good"), (100, "Moderate"), (150, "Poor"),
    (200, "Unhealthy"), (300, "Severe"), (float("inf"), "Hazardous"),
]


def aqi_to_category(aqi: float) -> str:
    """Rule-based AQI category, identical to the notebook's mapping."""
    for upper, label in AQI_BANDS:
        if aqi <= upper:
            return label
    return "Hazardous"


def build_features(df: pd.DataFrame, encoders: dict | None = None):
    """Add encoded and rolling columns.

    Pass ``encoders`` (dict of fitted LabelEncoders) to transform unseen data
    with the training-time vocabulary; omit it to fit fresh encoders.
    """
    df = df.copy()
    fitted = encoders is None
    encoders = {} if encoders is None else dict(encoders)

    def encode(col: str, key: str) -> None:
        if fitted:
            encoders[key] = LabelEncoder().fit(df[col])
        encoders[key] = encoders[key]
        df[key + "_encoded"] = encoders[key].transform(df[col])

    encode("Line", "Line")
    encode("Station_name", "Station")
    encode("AQI_category", "AQI_category")
    encode("Noise_Category", "Noise_category")

    # Rolling means are per station, in timestamp order.
    df = df.sort_values(["Station_name", "Timestamp_IST"]).reset_index(drop=True)
    df["AQI_rolling_3"] = df.groupby("Station_name")["AQI_value"].transform(
        lambda x: x.rolling(3, min_periods=1).mean())
    df["PM25_rolling_3"] = df.groupby("Station_name")["PM25"].transform(
        lambda x: x.rolling(3, min_periods=1).mean())

    # Median imputation of the model features (fit on this frame when training).
    if fitted:
        medians = df[FEATURE_COLS].median(numeric_only=True)
        encoders["_medians"] = medians.to_dict()
    medians = pd.Series(encoders["_medians"])
    df[FEATURE_COLS] = df[FEATURE_COLS].fillna(medians)

    return df, encoders
