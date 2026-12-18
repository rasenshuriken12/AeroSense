"""AeroSense API.

Run from the project root:
    uvicorn main:app --app-dir backend --reload
Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.model_loader import ModelUnavailable, load_bundle  # noqa: E402
from routes import analytics as analytics_routes  # noqa: E402
from routes import health as health_routes  # noqa: E402
from routes import model as model_routes  # noqa: E402
from routes import aqi as aqi_routes  # noqa: E402          # after the analytics import
from services.datastore import get_store  # noqa: E402
from utils import config  # noqa: E402
from utils.logging_conf import configure  # noqa: E402

configure()
log = logging.getLogger("aerosense")

@asynccontextmanager
async def lifespan(_: FastAPI):
    store = get_store()
    log.info("AeroSense ready: %s rows, %s stations", len(store.df), len(store.stations))
    try:
        b = load_bundle()
        log.info("model ready: %s (%s)", b.name, b.algorithm)
    except ModelUnavailable as exc:
        log.warning("model unavailable: %s", exc)
    yield


app = FastAPI(
    lifespan=lifespan,
    title=config.APP_NAME,
    version=config.APP_VERSION,
    description=(
        "Environmental intelligence API for the AeroSense dataset. "
        "Analytics endpoints aggregate recorded observations; /api/predict runs "
        "the trained AQI model. Predicted values are never presented as measurements."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local development; restrict before deploying
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(health_routes.router, prefix="/api")
app.include_router(analytics_routes.router, prefix="/api")
app.include_router(model_routes.router, prefix="/api")
app.include_router(aqi_routes.router, prefix="/api")        # after the model router


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500,
                        content={"detail": "internal error", "path": request.url.path})


if config.FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="frontend")
