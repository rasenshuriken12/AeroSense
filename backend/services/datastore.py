"""Dataset access layer.

Loads the cleaned dataset once, exposes filtering and station metadata.
All aggregation happens on copies of the filtered frame, so a request can
never mutate the shared data.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from utils import config

log = logging.getLogger("aerosense.datastore")

# Display names for the documented internal field names.
FIELD_LABELS = {
    "Line_ID": "Line / ID",
    "Line": "Line",
    "City": "City",
    "Station_name": "Station name",
    "Latitude": "Latitude",
    "Longitude": "Longitude",
    "Date": "Date",
    "Timestamp_IST": "Timestamp (IST)",
    "AQI_value": "AQI value",
    "AQI_category": "AQI category",
    "AQI_Color": "AQI Color",
    "PM25": "PM2.5 (µg/m³)",
    "PM10": "PM10 (µg/m³)",
    "NO2": "NO2 (µg/m³)",
    "SO2": "SO2 (µg/m³)",
    "Noise_Level_dBA": "Noise Level (dB(A))",
    "Noise_Category": "Noise Category",
    "Noise_Color": "Noise Color",
    "Hour": "Hour",
    "Month": "Month",
    "DayOfWeek": "Day of week",
}

AQI_COLORS = {
    "Good": "Green", "Moderate": "Yellow", "Poor": "Orange",
    "Unhealthy": "Red", "Severe": "Purple", "Hazardous": "Maroon",
}
NOISE_COLORS = {
    "Faint": "Green", "Moderate": "Yellow", "Loud": "Orange",
    "Very Loud": "Red", "Painful/Harmful": "Purple",
}
AQI_ORDER = ["Good", "Moderate", "Poor", "Unhealthy", "Severe", "Hazardous"]
NOISE_ORDER = ["Faint", "Moderate", "Loud", "Very Loud", "Painful/Harmful"]

POLLUTANTS = {
    "PM25": {"label": "PM2.5", "unit": "µg/m³", "limit": 60},
    "PM10": {"label": "PM10", "unit": "µg/m³", "limit": 100},
    "NO2": {"label": "NO2", "unit": "µg/m³", "limit": 80},
    "SO2": {"label": "SO2", "unit": "µg/m³", "limit": 80},
}


class DatasetStore:
    def __init__(self, path: Path):
        self.path = path
        self.df = self._load(path)
        self.df["_date"] = pd.to_datetime(self.df["Date"])
        self.df = self.df.sort_values(["Timestamp_IST"]).reset_index(drop=True)
        self.min_date = self.df["_date"].min().date()
        self.max_date = self.df["_date"].max().date()
        self.stations = self._stations()
        log.info("dataset loaded rows=%s stations=%s range=%s..%s",
                 len(self.df), len(self.stations), self.min_date, self.max_date)

    @staticmethod
    def _load(path: Path) -> pd.DataFrame:
        if not path.exists():
            raise RuntimeError(
                f"processed dataset not found at {path.name}. "
                "Run `python src/train.py` once to build it from data/raw."
            )
        df = pd.read_csv(path, encoding="utf-8-sig")
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
        df["Timestamp_IST"] = pd.to_datetime(df["Timestamp_IST"], errors="coerce")
        for col in ["AQI_value", "PM25", "PM10", "NO2", "SO2", "Noise_Level_dBA",
                    "Latitude", "Longitude"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        return df

    def _stations(self) -> list[dict]:
        out = []
        for (sid, name, line), g in self.df.groupby(["Line_ID", "Station_name", "Line"], sort=False):
            lat, lon = g["Latitude"].median(), g["Longitude"].median()
            out.append({
                "id": sid,
                "name": name,
                "line": line,
                "latitude": None if pd.isna(lat) else float(lat),
                "longitude": None if pd.isna(lon) else float(lon),
                "observations": int(len(g)),
                "first_seen": g["_date"].min().date().isoformat(),
                "last_seen": g["_date"].max().date().isoformat(),
                "avg_aqi": round(float(g["AQI_value"].mean()), 1),
                "avg_noise": round(float(g["Noise_Level_dBA"].mean()), 1),
            })
        out.sort(key=lambda s: ({"Western": 0, "Central": 1, "Harbour": 2}.get(s["line"], 9), s["id"]))
        return out

    # ------------------------------------------------------------------ filters
    def filter(self, start=None, end=None, stations=None, line=None) -> pd.DataFrame:
        df = self.df
        if start:
            df = df[df["_date"] >= pd.Timestamp(start)]
        if end:
            df = df[df["_date"] <= pd.Timestamp(end)]
        if stations:
            wanted = {s.strip().lower() for s in stations if s.strip()}
            df = df[df["Station_name"].str.lower().isin(wanted)]
        if line:
            df = df[df["Line"].str.lower() == line.strip().lower()]
        return df

    def previous_window(self, start, end, **kw) -> pd.DataFrame:
        """The equally long window immediately before [start, end]."""
        if not start or not end:
            return self.df.iloc[0:0]
        s, e = pd.Timestamp(start), pd.Timestamp(end)
        span = (e - s).days + 1
        prev_end = s - pd.Timedelta(days=1)
        prev_start = prev_end - pd.Timedelta(days=span - 1)
        return self.filter(start=prev_start.date().isoformat(),
                           end=prev_end.date().isoformat(), **kw)


@lru_cache(maxsize=1)
def get_store() -> DatasetStore:
    return DatasetStore(config.DATA_PATH)


def clean_json(obj):
    """Convert numpy / pandas scalars and NaN to JSON-safe values."""
    if isinstance(obj, dict):
        return {k: clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_json(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        obj = float(obj)
    if isinstance(obj, float):
        return None if (np.isnan(obj) or np.isinf(obj)) else round(obj, 2)
    if isinstance(obj, (pd.Timestamp,)):
        return obj.isoformat()
    return obj
