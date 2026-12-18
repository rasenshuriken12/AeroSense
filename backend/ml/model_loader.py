"""Loads the trained artifacts saved by src/train.py.

Nothing here trains or fits anything: it only reads the pickled model,
scaler, label encoders and metadata produced by the notebook pipeline.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache

import joblib

from utils import config

log = logging.getLogger("aerosense.model")


class ModelUnavailable(RuntimeError):
    pass


@dataclass
class ModelBundle:
    model: object
    scaler: object
    encoders: dict
    meta: dict
    metrics: dict

    @property
    def name(self) -> str:
        return self.meta.get("model_name", "unknown")

    @property
    def algorithm(self) -> str:
        return self.meta.get("algorithm", "unknown")

    @property
    def features(self) -> list[str]:
        return list(self.meta.get("features", []))


@lru_cache(maxsize=1)
def load_bundle() -> ModelBundle:
    d = config.MODELS_DIR
    files = {
        "model": d / "best_aqi_model.pkl",
        "scaler": d / "aqi_scaler.pkl",
        "line": d / "le_line.pkl",
        "station": d / "le_station.pkl",
        "aqi_cat": d / "le_aqi_cat.pkl",
        "noise_cat": d / "le_noise_cat.pkl",
        "meta": d / "model_meta.pkl",
    }
    missing = [p.name for p in files.values() if not p.exists()]
    if missing:
        raise ModelUnavailable(
            "model artifacts missing: " + ", ".join(missing) +
            ". Run `python src/train.py` to regenerate them from the notebook pipeline."
        )
    metrics = {}
    if config.METRICS_PATH.exists():
        with open(config.METRICS_PATH) as f:
            metrics = json.load(f)
    bundle = ModelBundle(
        model=joblib.load(files["model"]),
        scaler=joblib.load(files["scaler"]),
        encoders={
            "Line": joblib.load(files["line"]),
            "Station": joblib.load(files["station"]),
            "AQI_category": joblib.load(files["aqi_cat"]),
            "Noise_category": joblib.load(files["noise_cat"]),
        },
        meta=joblib.load(files["meta"]),
        metrics=metrics,
    )
    log.info("model loaded name=%s algorithm=%s features=%s",
             bundle.name, bundle.algorithm, len(bundle.features))
    return bundle
