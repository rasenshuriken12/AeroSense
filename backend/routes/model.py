from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ml.model_loader import ModelUnavailable, load_bundle
from ml.predictor import PredictionError, predict
from schemas.models import PredictRequest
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


@router.post("/predict")
def make_prediction(payload: PredictRequest) -> dict:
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
