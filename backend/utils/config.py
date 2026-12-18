"""Application settings. Paths are resolved from the project root, never hardcoded."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = Path(os.getenv("AEROSENSE_DATA", ROOT / "data" / "processed" / "mumbai_aqi_noise_clean.csv"))
RAW_PATH = Path(os.getenv("AEROSENSE_RAW_DATA", ROOT / "data" / "raw" / "Mumbai_AQI_Noise_Dataset.csv"))
MODELS_DIR = Path(os.getenv("AEROSENSE_MODELS", ROOT / "models"))
METRICS_PATH = Path(os.getenv("AEROSENSE_METRICS", ROOT / "reports" / "metrics.json"))
FORECAST_METRICS_PATH = Path(os.getenv("AEROSENSE_FORECAST_METRICS", ROOT / "reports" / "forecast_metrics.json"))
FRONTEND_DIR = Path(os.getenv("AEROSENSE_FRONTEND", ROOT / "frontend"))

APP_NAME = "AeroSense API"
APP_VERSION = "1.0.0"
MODEL_VERSION = "aqi-rf-v1"
MAX_PAGE_SIZE = 200
PREDICTION_HISTORY_LIMIT = 50
