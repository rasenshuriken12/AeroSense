"""Aggregation layer. Every function takes an already-filtered frame and
returns a JSON-ready dict; no function mutates its input."""
from __future__ import annotations

import numpy as np
import pandas as pd

from services.datastore import (AQI_COLORS, AQI_ORDER, FIELD_LABELS, NOISE_COLORS,
                                NOISE_ORDER, POLLUTANTS)

MIN_HOTSPOT_OBS = 20  # stations below this are not ranked as hotspots


def _trend(df: pd.DataFrame, col: str, granularity: str) -> list[dict]:
    if df.empty:
        return []
    g = df.set_index("_date")
    if granularity == "weekly":
        s = g[col].resample("W-MON", label="left", closed="left")
    elif granularity == "monthly":
        s = g[col].resample("MS")
    else:
        s = g[col].resample("D")
    agg = s.agg(["mean", "count"]).dropna(subset=["mean"])
    return [{"date": idx.date().isoformat(),
             "value": round(float(row["mean"]), 2),
             "n": int(row["count"])} for idx, row in agg.iterrows()]


def _category_counts(df: pd.DataFrame, col: str, order: list[str], colors: dict) -> list[dict]:
    counts = df[col].value_counts()
    total = int(counts.sum())
    out = []
    for cat in order:
        n = int(counts.get(cat, 0))
        if n == 0 and cat not in counts.index:
            continue
        out.append({"category": cat, "count": n, "color": colors.get(cat, "Grey"),
                    "share": round(100 * n / total, 1) if total else 0.0})
    # Any category present in the data but missing from the canonical order.
    for cat, n in counts.items():
        if cat not in order:
            out.append({"category": cat, "count": int(n), "color": colors.get(cat, "Grey"),
                        "share": round(100 * int(n) / total, 1) if total else 0.0})
    return out


def _pollutant_stats(df: pd.DataFrame) -> dict:
    out = {}
    for col, meta in POLLUTANTS.items():
        s = df[col].dropna()
        out[col] = {
            "label": meta["label"], "unit": meta["unit"], "limit": meta["limit"],
            "mean": round(float(s.mean()), 1) if len(s) else None,
            "min": round(float(s.min()), 1) if len(s) else None,
            "max": round(float(s.max()), 1) if len(s) else None,
            "valid": int(len(s)),
        }
    return out


def _station_ranking(df: pd.DataFrame, col: str, ascending: bool = False) -> list[dict]:
    g = df.groupby(["Line_ID", "Station_name", "Line"], as_index=False)[col].agg(["mean", "count"])
    g.columns = ["id", "station", "line", "value", "n"]
    g = g[g["n"] >= MIN_HOTSPOT_OBS].sort_values("value", ascending=ascending)
    return [{"id": r.id, "station": r.station, "line": r.line,
             "value": round(float(r.value), 1), "n": int(r.n)} for r in g.itertuples()]


def _energy_mean(values: pd.Series) -> float | None:
    """Energy-equivalent (Leq-style) average of decibel readings."""
    v = values.dropna()
    if not len(v):
        return None
    return round(float(10 * np.log10(np.mean(10 ** (v / 10)))), 1)


def _delta(now, before):
    if now is None or before in (None, 0):
        return None
    return round(float(now - before), 2)


def overview(df: pd.DataFrame, prev: pd.DataFrame, granularity: str = "daily") -> dict:
    avg_aqi = float(df["AQI_value"].mean()) if len(df) else None
    avg_noise = float(df["Noise_Level_dBA"].mean()) if len(df) else None
    p_aqi = float(prev["AQI_value"].mean()) if len(prev) else None
    p_noise = float(prev["Noise_Level_dBA"].mean()) if len(prev) else None

    recent = (df.sort_values("Timestamp_IST", ascending=False)
                .head(12)[["Line_ID", "Station_name", "Line", "Timestamp_IST", "AQI_value",
                           "AQI_category", "Noise_Level_dBA", "Noise_Category"]])

    return {
        "kpis": {
            "avg_aqi": round(avg_aqi, 1) if avg_aqi is not None else None,
            "avg_noise": round(avg_noise, 1) if avg_noise is not None else None,
            "stations": int(df["Line_ID"].nunique()),
            "station_names": int(df["Station_name"].nunique()),
            "observations": int(len(df)),
            "prev_avg_aqi": round(p_aqi, 1) if p_aqi is not None else None,
            "prev_avg_noise": round(p_noise, 1) if p_noise is not None else None,
            "delta_aqi": _delta(avg_aqi, p_aqi),
            "delta_noise": _delta(avg_noise, p_noise),
            "prev_observations": int(len(prev)),
        },
        "aqi_trend": _trend(df, "AQI_value", granularity),
        "noise_trend": _trend(df, "Noise_Level_dBA", granularity),
        "pollutants": _pollutant_stats(df),
        "aqi_categories": _category_counts(df, "AQI_category", AQI_ORDER, AQI_COLORS),
        "noise_categories": _category_counts(df, "Noise_Category", NOISE_ORDER, NOISE_COLORS),
        "aqi_hotspots": _station_ranking(df, "AQI_value")[:6],
        "noise_hotspots": _station_ranking(df, "Noise_Level_dBA")[:6],
        "recent": [{
            "id": r.Line_ID, "station": r.Station_name, "line": r.Line,
            "timestamp": r.Timestamp_IST.isoformat(),
            "aqi": int(r.AQI_value), "aqi_category": r.AQI_category,
            "aqi_color": AQI_COLORS.get(r.AQI_category, "Grey"),
            "noise": round(float(r.Noise_Level_dBA), 1),
            "noise_category": r.Noise_Category,
        } for r in recent.itertuples()],
        "meta": {
            "valid_observations": int(len(df)),
            "granularity": granularity,
            "min_obs_for_hotspot": MIN_HOTSPOT_OBS,
        },
    }


def air_quality(df: pd.DataFrame, pollutant: str = "PM25", granularity: str = "daily") -> dict:
    pollutant = pollutant if pollutant in POLLUTANTS else "PM25"
    aqi = df["AQI_value"].dropna()
    hist_col = pollutant
    values = df[hist_col].dropna()
    bins = np.histogram_bin_edges(values, bins=min(20, max(5, len(values) // 30 + 1))) if len(values) else []
    counts, _ = np.histogram(values, bins=bins) if len(values) else ([], [])
    histogram = [{"bin_start": round(float(bins[i]), 1),
                  "bin_end": round(float(bins[i + 1]), 1),
                  "count": int(counts[i])} for i in range(len(counts))]

    per_station = (df.groupby(["Line_ID", "Station_name", "Line"], as_index=False)[hist_col]
                     .agg(["mean", "min", "max", "count"]))
    per_station.columns = ["id", "station", "line", "mean", "min", "max", "n"]
    per_station = per_station.sort_values("mean", ascending=False)

    return {
        "pollutant": pollutant,
        "pollutant_label": POLLUTANTS[pollutant]["label"],
        "unit": POLLUTANTS[pollutant]["unit"],
        "summary": {
            "avg_aqi": round(float(aqi.mean()), 1) if len(aqi) else None,
            "max_aqi": int(aqi.max()) if len(aqi) else None,
            "min_aqi": int(aqi.min()) if len(aqi) else None,
            "stations": int(df["Line_ID"].nunique()),
            "observations": int(len(df)),
            "avg_concentration": round(float(values.mean()), 1) if len(values) else None,
            "max_concentration": round(float(values.max()), 1) if len(values) else None,
            "min_concentration": round(float(values.min()), 1) if len(values) else None,
        },
        "pollutants": _pollutant_stats(df),
        "trend": _trend(df, hist_col, granularity),
        "aqi_trend": _trend(df, "AQI_value", granularity),
        "station_ranking": [{"id": r.id, "station": r.station, "line": r.line,
                             "mean": round(float(r.mean), 1),
                             "min": round(float(r.min), 1),
                             "max": round(float(r.max), 1),
                             "n": int(r.n)} for r in per_station.itertuples()],
        "aqi_categories": _category_counts(df, "AQI_category", AQI_ORDER, AQI_COLORS),
        "histogram": histogram,
        "hotspots": _station_ranking(df, "AQI_value")[:6],
        "meta": {"valid_observations": int(len(df))},
    }


def noise(df: pd.DataFrame, granularity: str = "daily") -> dict:
    n = df["Noise_Level_dBA"].dropna()
    station_means = (df.groupby(["Line_ID", "Station_name", "Line"], as_index=False)["Noise_Level_dBA"]
                       .agg(["mean", "min", "max", "count"]))
    station_means.columns = ["id", "station", "line", "mean", "min", "max", "n"]
    station_means = station_means.sort_values("mean", ascending=False)

    scatter_df = (df.groupby(["Line_ID", "Station_name"], as_index=False)
                    .agg(aqi=("AQI_value", "mean"), noise=("Noise_Level_dBA", "mean"),
                         n=("AQI_value", "count")))
    scatter_df = scatter_df[scatter_df["n"] >= MIN_HOTSPOT_OBS]
    r = None
    if len(scatter_df) > 2:
        r = round(float(scatter_df["aqi"].corr(scatter_df["noise"])), 3)

    return {
        "kpis": {
            "avg_noise_arithmetic": round(float(n.mean()), 1) if len(n) else None,
            "avg_noise_energy_equivalent": _energy_mean(df["Noise_Level_dBA"]),
            "max_noise": round(float(n.max()), 1) if len(n) else None,
            "min_noise": round(float(n.min()), 1) if len(n) else None,
            "stations": int(df["Line_ID"].nunique()),
            "observations": int(len(n)),
        },
        "trend": _trend(df, "Noise_Level_dBA", granularity),
        "station_comparison": [{"id": r_.id, "station": r_.station, "line": r_.line,
                                "mean": round(float(r_.mean), 1),
                                "min": round(float(r_.min), 1),
                                "max": round(float(r_.max), 1),
                                "n": int(r_.n)} for r_ in station_means.itertuples()],
        "categories": _category_counts(df, "Noise_Category", NOISE_ORDER, NOISE_COLORS),
        "hotspots": _station_ranking(df, "Noise_Level_dBA")[:8],
        "scatter": [{"id": r_.Line_ID, "station": r_.Station_name, "aqi": round(float(r_.aqi), 1),
                     "noise": round(float(r_.noise), 1), "n": int(r_.n)}
                    for r_ in scatter_df.itertuples()],
        "correlation": {
            "pearson_r": r,
            "n_stations": int(len(scatter_df)),
            "basis": "station means",
            "caveat": "Correlation does not establish causation.",
        },
        "notes": {
            "mean_method": "avg_noise_arithmetic is the arithmetic mean of dB(A) readings "
                           "and is not a physically equivalent sound level. "
                           "avg_noise_energy_equivalent is the energy-equivalent (Leq-style) "
                           "average of the same readings.",
            "categories": "Categories follow the supplied dataset's methodology, not "
                          "residential/commercial zoning limits.",
        },
        "meta": {"valid_observations": int(len(n))},
    }


def observations(df: pd.DataFrame, page: int, page_size: int, search: str | None,
                 aqi_category: str | None, noise_category: str | None,
                 sort_by: str, sort_dir: str) -> dict:
    d = df
    if search:
        q = search.strip().lower()
        d = d[d["Station_name"].str.lower().str.contains(q, na=False)
              | d["Line"].str.lower().str.contains(q, na=False)
              | d["Line_ID"].str.lower().str.contains(q, na=False)]
    if aqi_category:
        d = d[d["AQI_category"].isin([c.strip() for c in aqi_category.split(",")])]
    if noise_category:
        d = d[d["Noise_Category"].isin([c.strip() for c in noise_category.split(",")])]

    sortable = {"Date", "Timestamp_IST", "AQI_value", "PM25", "PM10", "NO2", "SO2",
                "Noise_Level_dBA", "Station_name", "Line"}
    sort_by = sort_by if sort_by in sortable else "Timestamp_IST"
    d = d.sort_values(sort_by, ascending=(sort_dir == "asc"))

    total = int(len(d))
    start = (page - 1) * page_size
    page_df = d.iloc[start:start + page_size]

    rows = []
    for r in page_df.itertuples():
        rows.append({
            "line_id": r.Line_ID, "line": r.Line, "city": r.City,
            "station": r.Station_name,
            "latitude": r.Latitude, "longitude": r.Longitude,
            "date": r.Date.date().isoformat(),
            "timestamp": r.Timestamp_IST.isoformat(),
            "aqi": None if pd.isna(r.AQI_value) else int(r.AQI_value),
            "aqi_category": r.AQI_category,
            "aqi_color": AQI_COLORS.get(r.AQI_category, "Grey"),
            "pm25": None if pd.isna(r.PM25) else round(float(r.PM25), 1),
            "pm10": None if pd.isna(r.PM10) else round(float(r.PM10), 1),
            "no2": None if pd.isna(r.NO2) else round(float(r.NO2), 1),
            "so2": None if pd.isna(r.SO2) else round(float(r.SO2), 1),
            "noise": None if pd.isna(r.Noise_Level_dBA) else round(float(r.Noise_Level_dBA), 1),
            "noise_category": r.Noise_Category,
            "noise_color": NOISE_COLORS.get(r.Noise_Category, "Grey"),
        })

    return {
        "total": total, "page": page, "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "rows": rows,
        "columns": FIELD_LABELS,
    }


def data_quality(df: pd.DataFrame) -> dict:
    missing = {FIELD_LABELS.get(c, c): int(df[c].isna().sum())
               for c in df.columns if c in FIELD_LABELS}
    expected_dates = int(df["_date"].nunique())
    coverage = []
    for (sid, name, line), g in df.groupby(["Line_ID", "Station_name", "Line"]):
        coverage.append({
            "id": sid, "station": name, "line": line,
            "observations": int(len(g)),
            "dates_present": int(g["_date"].nunique()),
            "coverage_pct": round(100 * g["_date"].nunique() / expected_dates, 1) if expected_dates else 0.0,
        })
    coverage.sort(key=lambda c: c["coverage_pct"])
    return {
        "total_records": int(len(df)),
        "unique_stations": int(df["Line_ID"].nunique()),
        "unique_station_names": int(df["Station_name"].nunique()),
        "date_min": df["_date"].min().date().isoformat(),
        "date_max": df["_date"].max().date().isoformat(),
        "missing_by_column": missing,
        "missing_total": int(sum(missing.values())),
        "duplicate_records": int(df["is_duplicate"].sum()) if "is_duplicate" in df else 0,
        "valid_coordinates": int(df["coord_valid"].sum()) if "coord_valid" in df else 0,
        "invalid_coordinates": int((~df["coord_valid"]).sum()) if "coord_valid" in df else 0,
        "coverage": coverage,
        "notes": [
            "Missing values are reported, never filled with zero.",
            "Duplicate key: one reading per station per timestamp.",
            "Stations with less than full date coverage are listed at the top of the coverage table.",
        ],
    }
