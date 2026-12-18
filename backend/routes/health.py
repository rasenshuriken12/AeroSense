from __future__ import annotations

from fastapi import APIRouter

from ml.model_loader import ModelUnavailable, load_bundle
from services.datastore import get_store
from utils import config

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    store = get_store()
    try:
        load_bundle()
        model_loaded = True
    except ModelUnavailable:
        model_loaded = False
    return {
        "status": "ok" if model_loaded else "degraded",
        "version": config.APP_VERSION,
        "dataset_rows": int(len(store.df)),
        "model_loaded": model_loaded,
        "date_range": {"min": store.min_date.isoformat(), "max": store.max_date.isoformat()},
    }
