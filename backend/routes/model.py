from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from ml.forecaster import (ForecastError, ForecastUnavailable, forecast_next_day,
                           forecast_summary)
from ml.model_loader import ModelUnavailable, load_bundle
from ml.predictor import (ObservationNotFound, PredictionError, estimate_observation,
                          forecast_support, predict, predict_observation, station_residuals)
from schemas.models import (EstimateRequest, ForecastRequest, PredictObservationRequest,
                            PredictRequest)
from services import predictions
from utils import config

router = APIRouter(tags=["model"])


@router.get("/model/info")
def model_info() -> dict:
    try:
        b = load_bundle()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {
        "model_name": b.name,
        "algorithm": b.algorithm,
        "model_version": config.MODEL_VERSION,
        "trained_at": b.meta.get("trained_at"),
        "target": b.meta.get("target"),
        "features": b.features,
        "lagged_aqi_features": b.meta.get("lagged_aqi_features", []),
        "hyperparameters": b.meta.get("hyperparameters"),
        "split": b.meta.get("split"),
        "dataset": b.meta.get("dataset"),
        "versions": b.meta.get("versions"),
        "stations_supported": len(b.encoders["Station"].classes_),
        "lines_supported": list(b.encoders["Line"].classes_),
        "leakage_warning": b.metrics.get("leakage_warning"),
    }


@router.get("/model/metrics")
def model_metrics() -> dict:
    try:
        b = load_bundle()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return b.metrics


@router.get("/model/forecast-support")
def model_forecast_support() -> dict:
    """Whether the *estimation* model can honestly offer a forecast interface."""
    try:
        return forecast_support()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/model/forecast-info")
def model_forecast_info() -> dict:
    """Model card for the experimental next-day forecaster."""
    return forecast_summary()


@router.post("/model/estimate")
def estimate(payload: EstimateRequest) -> dict:
    """Estimate AQI for a recorded observation, addressed by station identity."""
    try:
        bundle = load_bundle()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    try:
        result = estimate_observation(payload.station_id, payload.date, bundle)
    except ObservationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PredictionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    predictions.add({
        "predicted_at": result["predicted_at"],
        "station": f'{result["station"]} ({result["station_id"]})',
        "date": result["date"],
        "predicted_aqi": result["predicted_aqi"],
        "predicted_category": result["predicted_category"],
        "actual_aqi": result["observation"]["aqi"],
        "absolute_error": result["absolute_error"],
    })
    return result


@router.post("/model/forecast")
def forecast(payload: ForecastRequest) -> dict:
    """Next-day AQI forecast from the separate chronological forecaster."""
    try:
        result = forecast_next_day(payload.station_id, payload.origin_date)
    except ForecastUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ForecastError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    predictions.add({
        "predicted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "station": f'{result["station"]} ({result["station_id"]})',
        "date": result["forecast_date"],
        "predicted_aqi": result["predicted_aqi"],
        "predicted_category": result["predicted_category"],
        "actual_aqi": None,
        "absolute_error": None,
    })
    return result


@router.post("/model/predict-observation")
def predict_recorded_observation(payload: PredictObservationRequest) -> dict:
    """Predict a reading that already exists, and score it against the record."""
    try:
        bundle = load_bundle()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    try:
        result = predict_observation(payload.station, payload.date, bundle)
    except ObservationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PredictionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    predictions.add({
        "predicted_at": result["predicted_at"],
        "station": result["station"],
        "date": result["date"],
        "predicted_aqi": result["predicted_aqi"],
        "predicted_category": result["predicted_category"],
        "actual_aqi": result["observation"]["aqi"],
        "absolute_error": result["absolute_error"],
    })
    return result


@router.get("/model/residuals")
def model_residuals(station: str = Query(..., min_length=1, max_length=80)) -> dict:
    """Predicted vs recorded AQI across one station's observations (in-sample)."""
    try:
        bundle = load_bundle()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    try:
        return station_residuals(station, bundle)
    except PredictionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/predict")
def make_prediction(payload: PredictRequest) -> dict:
    """Free-input prediction. Kept for callers that supply their own readings."""
    try:
        bundle = load_bundle()
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    try:
        result = predict(payload.model_dump(), bundle)
    except PredictionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    predictions.add({
        "predicted_at": result["predicted_at"],
        "station": payload.station,
        "date": payload.date,
        "predicted_aqi": result["predicted_aqi"],
        "predicted_category": result["predicted_category"],
        "actual_aqi": (result["ground_truth"] or {}).get("aqi"),
    })
    return result


@router.get("/predictions/history")
def prediction_history(limit: int = Query(20, ge=1, le=config.PREDICTION_HISTORY_LIMIT)) -> dict:
    rows = predictions.recent(limit)
    return {"count": len(rows), "limit": config.PREDICTION_HISTORY_LIMIT, "predictions": rows}

