"""Request and response schemas."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class HealthResponse(BaseModel):
    status: str
    version: str
    dataset_rows: int
    model_loaded: bool


class PredictRequest(BaseModel):
    """Inputs for a single AQI prediction.

    The feature set is fixed by the trained model: Latitude, Longitude, Hour,
    Month, DayOfWeek, PM25, PM10, NO2, SO2, Noise_Level_dBA, Line_encoded,
    Station_encoded, AQI_rolling_3, PM25_rolling_3. Coordinates, calendar
    fields and encodings are derived server-side from the station and date.
    """

    station: str = Field(..., min_length=1, max_length=80)
    date: str = Field(..., description="Observation date, YYYY-MM-DD (IST)")
    pm25: float = Field(..., ge=0, le=1000, description="PM2.5, µg/m³")
    pm10: float = Field(..., ge=0, le=1500, description="PM10, µg/m³")
    no2: float = Field(..., ge=0, le=1000, description="NO2, µg/m³")
    so2: float = Field(..., ge=0, le=2000, description="SO2, µg/m³")
    noise_dba: float = Field(..., ge=0, le=140, description="Noise level, dB(A)")
    hour: int | None = Field(None, ge=0, le=23)
    aqi_rolling_3: float | None = Field(None, ge=0, le=500,
        description="Trailing 3-observation mean AQI. Derived from history when omitted.")
    pm25_rolling_3: float | None = Field(None, ge=0, le=1000,
        description="Trailing 3-observation mean PM2.5. Derived from history when omitted.")

    @field_validator("station")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("date")
    @classmethod
    def iso_date(cls, v: str) -> str:
        from datetime import date as _date
        try:
            return _date.fromisoformat(v.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("date must be YYYY-MM-DD") from exc


class PredictObservationRequest(BaseModel):
    """Predict a reading that already exists in the dataset."""

    station: str = Field(..., min_length=1, max_length=80)
    date: str = Field(..., description="Observation date, YYYY-MM-DD (IST)")

    @field_validator("station")
    @classmethod
    def strip_station(cls, v: str) -> str:
        return v.strip()

    @field_validator("date")
    @classmethod
    def iso_day(cls, v: str) -> str:
        from datetime import date as _date
        try:
            return _date.fromisoformat(v.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("date must be YYYY-MM-DD") from exc


class PredictionResponse(BaseModel):
    predicted_aqi: float
    predicted_category: str
    predicted_color: str
    model_name: str
    model_version: str
    predicted_at: str
    inputs: dict[str, Any]
    derived_inputs: dict[str, Any]
    ground_truth: dict[str, Any] | None
    explanation: str
    warnings: list[str]


class ErrorResponse(BaseModel):
    detail: str
    hint: str | None = None


SortDir = Literal["asc", "desc"]


# ── redesigned prediction module ─────────────────────────────────────────────

class EstimateRequest(BaseModel):
    """Estimate AQI for a recorded observation, identified by station identity."""

    station_id: str = Field(..., min_length=3, max_length=8, description="Line / ID, e.g. W-03 or C-03")
    date: str = Field(..., description="Observation date, YYYY-MM-DD")

    @field_validator("station_id")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("date")
    @classmethod
    def iso_day(cls, v: str) -> str:
        from datetime import date as _date
        try:
            return _date.fromisoformat(v.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("date must be YYYY-MM-DD") from exc


class ForecastRequest(BaseModel):
    """Next-day forecast. Origin defaults to the station's latest observation."""

    station_id: str = Field(..., min_length=3, max_length=8)
    origin_date: str | None = Field(None, description="YYYY-MM-DD; defaults to the latest observation")

    @field_validator("station_id")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("origin_date")
    @classmethod
    def iso_origin(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        from datetime import date as _date
        try:
            return _date.fromisoformat(v.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("origin_date must be YYYY-MM-DD") from exc


class AqiCalculateRequest(BaseModel):
    """Any subset of CPCB pollutants; only supplied values are used."""

    pm25: float | None = Field(None, ge=0, le=500)
    pm10: float | None = Field(None, ge=0, le=600)
    no2: float | None = Field(None, ge=0, le=500)
    so2: float | None = Field(None, ge=0, le=2000)
    co: float | None = Field(None, ge=0, le=50, description="mg/m³")
    o3: float | None = Field(None, ge=0, le=1000)
    nh3: float | None = Field(None, ge=0, le=3000)
    pb: float | None = Field(None, ge=0, le=5)


class AqiScenarioRequest(BaseModel):
    """Base observation plus hypothetical concentrations."""

    station_id: str = Field(..., min_length=3, max_length=8)
    date: str = Field(..., description="Base observation date, YYYY-MM-DD")
    pm25: float | None = Field(None, ge=0, le=500)
    pm10: float | None = Field(None, ge=0, le=600)
    no2: float | None = Field(None, ge=0, le=500)
    so2: float | None = Field(None, ge=0, le=2000)

    @field_validator("station_id")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("date")
    @classmethod
    def iso_day(cls, v: str) -> str:
        from datetime import date as _date
        try:
            return _date.fromisoformat(v.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("date must be YYYY-MM-DD") from exc

