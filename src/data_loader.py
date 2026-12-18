"""Load and clean the raw AeroSense dataset.

Mirrors section 2-4 of notebooks/AQI_NPI.ipynb exactly: same file, same
column renaming, same date parsing, same drop of missing targets.
"""
from __future__ import annotations

import pandas as pd

# Raw CSV header -> internal identifier used by the model and the API.
# Documented mapping; the raw names are kept in RAW_COLUMNS for reference.
COLUMN_MAP = {
    "Line / ID": "Line_ID",
    "Line": "Line",
    "City": "City",
    "Station name": "Station_name",
    "Latitude": "Latitude",
    "Longitude": "Longitude",
    "Date": "Date",
    "Timestamp (IST)": "Timestamp_IST",
    "AQI value": "AQI_value",
    "AQI category": "AQI_category",
    "AQI Color": "AQI_Color",
    "PM2.5 (µg/m³)": "PM25",
    "PM10 (µg/m³)": "PM10",
    "NO2 (µg/m³)": "NO2",
    "SO2 (µg/m³)": "SO2",
    "Noise Level (dB(A))": "Noise_Level_dBA",
    "Noise Category": "Noise_Category",
    "Noise Color": "Noise_Color",
}
RAW_COLUMNS = list(COLUMN_MAP)
INTERNAL_COLUMNS = list(COLUMN_MAP.values())

MEASUREMENT_COLUMNS = ["PM25", "PM10", "NO2", "SO2", "Noise_Level_dBA", "AQI_value"]
IDENTIFIER_COLUMNS = ["Line_ID", "Line"]  # never treated as measurements


def load_raw(path: str) -> pd.DataFrame:
    """Read the raw CSV (BOM-safe) and rename its columns."""
    df = pd.read_csv(path, encoding="utf-8-sig")
    missing = [c for c in RAW_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"raw dataset is missing required columns: {missing}")
    df = df.rename(columns=COLUMN_MAP)
    return df


def parse_datetimes(df: pd.DataFrame) -> pd.DataFrame:
    """Parse Date and Timestamp_IST, preserving IST wall-clock time."""
    df = df.copy()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df["Timestamp_IST"] = pd.to_datetime(df["Timestamp_IST"], errors="coerce")
    df["Hour"] = df["Timestamp_IST"].dt.hour
    df["Month"] = df["Date"].dt.month
    df["DayOfWeek"] = df["Date"].dt.dayofweek
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Drop rows with no target and flag duplicate / invalid-coordinate rows.

    Records are not silently deleted: duplicates and invalid coordinates are
    flagged in dedicated boolean columns so the API can report them.
    """
    df = parse_datetimes(df)
    df = df.dropna(subset=["AQI_value"]).reset_index(drop=True)

    # Record key: one reading per station per timestamp.
    key = ["Station_name", "Timestamp_IST"]
    df["is_duplicate"] = df.duplicated(subset=key, keep="first")

    lat, lon = df["Latitude"], df["Longitude"]
    df["coord_valid"] = (
        lat.notna() & lon.notna()
        & lat.between(-90, 90) & lon.between(-180, 180)
    )
    return df
