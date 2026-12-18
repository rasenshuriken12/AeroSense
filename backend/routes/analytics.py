from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from routes.deps import Granularity, parse_filters
from services import analytics
from services.datastore import get_store

router = APIRouter(tags=["analytics"])


@router.get("/stations")
def stations() -> dict:
    store = get_store()
    return {
        "stations": store.stations,
        "lines": sorted({s["line"] for s in store.stations}),
        "count": len(store.stations),
        "date_range": {"min": store.min_date.isoformat(), "max": store.max_date.isoformat()},
    }


@router.get("/stations/latest")
def stations_latest(f: dict = Depends(parse_filters)) -> dict:
    """Latest recorded observation per station inside the selected window."""
    df = get_store().filter(f["start"], f["end"], f["stations"], f["line"])
    if df.empty:
        return {"stations": [], "count": 0, "filters": f}
    latest = (df.sort_values("Timestamp_IST")
                .groupby("Line_ID", as_index=False).tail(1)
                .sort_values(["Line", "Line_ID"]))
    rows = []
    for r in latest.itertuples():
        rows.append({
            "id": r.Line_ID, "station": r.Station_name, "line": r.Line,
            "latitude": r.Latitude, "longitude": r.Longitude,
            "timestamp": r.Timestamp_IST.isoformat(),
            "aqi": int(r.AQI_value), "aqi_category": r.AQI_category,
            "aqi_color": analytics.AQI_COLORS.get(r.AQI_category, "Grey"),
            "pm25": round(float(r.PM25), 1), "pm10": round(float(r.PM10), 1),
            "no2": round(float(r.NO2), 1), "so2": round(float(r.SO2), 1),
            "noise": round(float(r.Noise_Level_dBA), 1),
            "noise_category": r.Noise_Category,
            "noise_color": analytics.NOISE_COLORS.get(r.Noise_Category, "Grey"),
        })
    return {"stations": rows, "count": len(rows), "filters": f,
            "selection_rule": "latest Timestamp_IST per Line / ID within the selected window"}


@router.get("/stations/{station}/history")
def station_history(station: str) -> dict:
    """Every recorded observation for one station identity, in date order.

    ``station`` accepts a Line / ID (``W-03``, ``C-03``) so the two Dadar
    stations stay separate, or a station name for backwards compatibility.
    """
    store = get_store()
    key = station.strip()
    if key.upper() in set(store.df["Line_ID"].unique()):
        df = store.df[store.df["Line_ID"] == key.upper()]
    else:
        df = store.df[store.df["Station_name"].str.lower() == key.lower()]
    if df.empty:
        raise HTTPException(status_code=404, detail=f"unknown station '{station}'")
    df = df.sort_values("Timestamp_IST")

    observations = [{
        "date": r.Date.date().isoformat(),
        "timestamp": r.Timestamp_IST.isoformat(),
        "aqi": int(r.AQI_value),
        "aqi_category": r.AQI_category,
        "aqi_color": analytics.AQI_COLORS.get(r.AQI_category, "Grey"),
        "pm25": round(float(r.PM25), 1),
        "pm10": round(float(r.PM10), 1),
        "no2": round(float(r.NO2), 1),
        "so2": round(float(r.SO2), 1),
        "noise": round(float(r.Noise_Level_dBA), 1),
        "noise_category": r.Noise_Category,
        # the model needs a trailing AQI mean, so a station's first day is not predictable
        "predictable": i > 0,
    } for i, r in enumerate(df.itertuples())]

    hours = sorted({t.hour for t in df["Timestamp_IST"]})
    first = df.iloc[0]
    return {
        "station": first["Station_name"],
        "station_id": first["Line_ID"],
        "station_ids": sorted(df["Line_ID"].unique().tolist()),
        "stations": [{"id": r.Line_ID, "name": r.Station_name, "line": r.Line,
                      "latitude": float(r.Latitude), "longitude": float(r.Longitude)}
                     for r in df.groupby("Line_ID").head(1).itertuples()],
        "line": first["Line"],
        "latitude": float(first["Latitude"]),
        "longitude": float(first["Longitude"]),
        "count": len(observations),
        "date_min": observations[0]["date"],
        "date_max": observations[-1]["date"],
        "observation_hours": hours,
        "note": "One reading per day at this station's own reporting time; "
                "no hourly series exists in the dataset.",
        "observations": observations,
    }


@router.get("/observations/export")
def observations_export(f: dict = Depends(parse_filters),
                        aqi_category: str | None = Query(None),
                        noise_category: str | None = Query(None),
                        search: str | None = Query(None)) -> StreamingResponse:
    """CSV of every matching record, not just the visible page."""
    df = get_store().filter(f["start"], f["end"], f["stations"], f["line"])
    if search:
        q = search.strip().lower()
        df = df[df["Station_name"].str.lower().str.contains(q, na=False)]
    if aqi_category:
        df = df[df["AQI_category"].isin([c.strip() for c in aqi_category.split(",")])]
    if noise_category:
        df = df[df["Noise_Category"].isin([c.strip() for c in noise_category.split(",")])]

    cols = {
        "Line_ID": "Line / ID", "Line": "Line", "City": "City",
        "Station_name": "Station name", "Latitude": "Latitude", "Longitude": "Longitude",
        "Date": "Date", "Timestamp_IST": "Timestamp (IST)", "AQI_value": "AQI value",
        "AQI_category": "AQI category", "AQI_Color": "AQI Color",
        "PM25": "PM2.5 (µg/m³)", "PM10": "PM10 (µg/m³)", "NO2": "NO2 (µg/m³)",
        "SO2": "SO2 (µg/m³)", "Noise_Level_dBA": "Noise Level (dB(A))",
        "Noise_Category": "Noise Category", "Noise_Color": "Noise Color",
    }
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(cols.values())
    for r in df.sort_values("Timestamp_IST").itertuples():
        writer.writerow([
            r.Line_ID, r.Line, r.City, r.Station_name, r.Latitude, r.Longitude,
            r.Date.date().isoformat(), r.Timestamp_IST.isoformat(sep=" "),
            r.AQI_value, r.AQI_category, r.AQI_Color, r.PM25, r.PM10, r.NO2, r.SO2,
            r.Noise_Level_dBA, r.Noise_Category, r.Noise_Color,
        ])
    buf.seek(0)
    filename = f"aerosense_observations_{f['start'] or 'start'}_{f['end'] or 'end'}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/overview")
def overview(f: dict = Depends(parse_filters),
             granularity: Granularity = Query("daily")) -> dict:
    store = get_store()
    df = store.filter(f["start"], f["end"], f["stations"], f["line"])
    prev = store.previous_window(f["start"], f["end"], stations=f["stations"], line=f["line"])
    data = analytics.overview(df, prev, granularity)
    data["filters"] = f
    return data


@router.get("/air-quality")
def air_quality(f: dict = Depends(parse_filters),
                pollutant: str = Query("PM25", pattern="^(PM25|PM10|NO2|SO2)$"),
                granularity: Granularity = Query("daily")) -> dict:
    df = get_store().filter(f["start"], f["end"], f["stations"], f["line"])
    data = analytics.air_quality(df, pollutant, granularity)
    data["filters"] = f
    return data


@router.get("/noise")
def noise(f: dict = Depends(parse_filters),
          granularity: Granularity = Query("daily")) -> dict:
    df = get_store().filter(f["start"], f["end"], f["stations"], f["line"])
    data = analytics.noise(df, granularity)
    data["filters"] = f
    return data


@router.get("/observations")
def observations(f: dict = Depends(parse_filters),
                 page: int = Query(1, ge=1),
                 page_size: int = Query(25, ge=1, le=200),
                 search: str | None = Query(None, max_length=80),
                 aqi_category: str | None = Query(None),
                 noise_category: str | None = Query(None),
                 sort_by: str = Query("Timestamp_IST"),
                 sort_dir: str = Query("desc", pattern="^(asc|desc)$")) -> dict:
    df = get_store().filter(f["start"], f["end"], f["stations"], f["line"])
    return analytics.observations(df, page, page_size, search, aqi_category,
                                  noise_category, sort_by, sort_dir)


@router.get("/data-quality")
def data_quality() -> dict:
    store = get_store()
    return analytics.data_quality(store.df)
