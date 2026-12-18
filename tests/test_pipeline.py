"""Data and model artifact integrity."""
from __future__ import annotations

import pandas as pd
import pytest


def test_raw_dataset_schema(store):
    cols = set(store.df.columns)
    for expected in ["Line_ID", "Line", "Station_name", "Latitude", "Longitude", "Date",
                     "Timestamp_IST", "AQI_value", "AQI_category", "PM25", "PM10", "NO2",
                     "SO2", "Noise_Level_dBA", "Noise_Category"]:
        assert expected in cols


def test_every_station_has_every_date(store):
    per_station = store.df.groupby("Line_ID")["Date"].nunique()
    assert per_station.nunique() == 1
    assert per_station.iloc[0] == store.df["Date"].nunique()


def test_categories_match_bands(store):
    def band(aqi):
        if aqi <= 50: return "Good"
        if aqi <= 100: return "Moderate"
        if aqi <= 150: return "Poor"
        if aqi <= 200: return "Unhealthy"
        if aqi <= 300: return "Severe"
        return "Hazardous"

    expected = store.df["AQI_value"].map(band)
    assert (expected == store.df["AQI_category"]).all()


def test_no_missing_or_duplicate_records(store):
    assert store.df["AQI_value"].notna().all()
    assert store.df["PM25"].notna().all()
    assert store.df.duplicated(subset=["Station_name", "Timestamp_IST"]).sum() == 0


def test_model_feature_order_matches_metadata(store):
    from ml.model_loader import load_bundle
    from src.preprocessing import FEATURE_COLS

    bundle = load_bundle()
    assert bundle.features == FEATURE_COLS
    assert bundle.meta["target"] == "AQI_value"
    assert "AQI_value" not in bundle.features


def test_encoders_cover_every_station(store):
    from ml.model_loader import load_bundle

    bundle = load_bundle()
    known = set(bundle.encoders["Station"].classes_)
    assert set(store.df["Station_name"].unique()) <= known


def test_metrics_file_is_complete():
    from ml.model_loader import load_bundle

    metrics = load_bundle().metrics
    assert {r["model"] for r in metrics["comparison"]} >= {"Random Forest", "Gradient Boosting", "Linear Regression"}
    assert metrics["split"]["test_rows"] > 0
    assert metrics["leakage_warning"]
