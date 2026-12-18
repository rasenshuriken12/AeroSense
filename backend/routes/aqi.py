"""CPCB AQI calculation engine endpoints — no ML involved."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from schemas.models import AqiCalculateRequest, AqiScenarioRequest
from services import aqi_engine
from services.datastore import get_store

router = APIRouter(tags=["aqi"])


@router.get("/aqi/breakpoints")
def breakpoints() -> dict:
    """The CPCB tables the engine uses, so the UI can show its method."""
    return {
        "pollutants": aqi_engine.BREAKPOINTS,
        "available_in_dataset": aqi_engine.DATASET_POLLUTANTS,
        "categories": [{"max": m, "label": l, "color": c} for m, l, c in aqi_engine.CATEGORY_BANDS],
    }


@router.post("/aqi/calculate")
def calculate(payload: AqiCalculateRequest) -> dict:
    values = {k: v for k, v in payload.model_dump().items() if v is not None}
    try:
        return aqi_engine.calculate(values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/aqi/scenario")
def scenario(payload: AqiScenarioRequest) -> dict:
    """Hypothetical concentrations against a recorded baseline."""
    store = get_store()
    rows = store.df[(store.df["Line_ID"] == payload.station_id) & (store.df["_date"] == payload.date)]
    if rows.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No observation recorded for station {payload.station_id} on {payload.date}.",
        )
    obs = rows.iloc[0]
    base = {
        "pm25": float(obs["PM25"]),
        "pm10": float(obs["PM10"]),
        "no2": float(obs["NO2"]),
        "so2": float(obs["SO2"]),
    }
    changed = {k: v for k, v in payload.model_dump().items()
               if k in base and v is not None}
    result = aqi_engine.scenario(base, changed)
    result["station_id"] = payload.station_id
    result["station"] = obs["Station_name"]
    result["line"] = obs["Line"]
    result["date"] = payload.date
    result["recorded_aqi"] = int(obs["AQI_value"])
    result["recorded_category"] = obs["AQI_category"]
    result["baseline_note"] = (
        "The recorded AQI in this dataset was produced by the dataset's own category mapping "
        "over four pollutants; the CPCB engine recomputes an index from the same four "
        "concentrations, so the two numbers need not match exactly."
    )
    return result

