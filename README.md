# AeroSense — AI-Powered Urban Environmental Intelligence

A full-stack environmental analytics application for Mumbai air quality and noise data:
interactive dashboards, a geospatial explorer, a dataset workbench, and a live
scikit-learn model that estimates AQI from concurrent pollutant readings.

> **Data provenance.** The dataset shipped here is **simulated** — generated for this
> project, not measured by CPCB or MPCB stations. Every screen that shows a reading is
> showing a modelled value. Do not quote these numbers as environmental measurements.

---

## 1. What it does

| Area | Capability |
|---|---|
| Overview | KPI cards with previous-period comparison, AQI and noise trends (daily / weekly / monthly), category mix, pollutant averages, hotspot rankings, recent observations |
| Air Quality | Per-pollutant analytics (PM2.5, PM10, NO2, SO2) with own units, trend, distribution, station ranking, AQI band frequency |
| Noise | Arithmetic and energy-equivalent (Leq) means, trend, station comparison, loudness bands, AQI-vs-noise scatter with correlation and caveat |
| Geo Explorer | Leaflet map, AQI / noise / combined layers, station search, popups with every pollutant, legend |
| ML Prediction | Form → FastAPI → saved Random Forest → prediction card with predicted vs recorded AQI, derived inputs, caveats, history |
| Data Explorer | Search, band filters, sorting, pagination, CSV export, data-quality panel, per-station coverage |
| About Model | Dataset, methodology, real metrics, feature importance, residuals, confusion matrix, limitations, versions |

The UI distinguishes **recorded observations**, **calculated indicators** (bands, means,
correlations) and **model predictions**, and it labels the offline demo snapshot.

---

## 2. Architecture

```
Browser (HTML/CSS/vanilla JS, Chart.js, Leaflet)
        │  fetch /api/*
        ▼
FastAPI  ── routes ──► services/analytics.py  (pandas aggregation, no ML)
         └─ routes ──► ml/predictor.py        (scaler + model + encoders)
                              │
                              ▼
                    models/*.pkl (joblib)
                              ▲
                    src/train.py (training pipeline)
                              ▲
                    data/processed/*.csv
```

Model inference is kept out of the aggregation layer: `/api/overview`, `/api/air-quality`
and friends never touch the model, and `/api/predict` never touches the aggregations.

---

## 3. Quick start

```bash
cd mumbai-aqi-noise            # this project folder
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1. Build the processed dataset + model artifacts (once)
python src/train.py

# 2. Run the app (serves the API and the frontend together)
uvicorn main:app --app-dir backend --reload --port 8000
```

Open <http://127.0.0.1:8000> for the app and <http://127.0.0.1:8000/docs> for the
OpenAPI documentation.

`src/train.py` writes:

```
data/processed/mumbai_aqi_noise_clean.csv
models/best_aqi_model.pkl  models/aqi_scaler.pkl
models/le_line.pkl  models/le_station.pkl  models/le_aqi_cat.pkl  models/le_noise_cat.pkl
models/model_meta.pkl
reports/metrics.json
```

The frontend can also be opened straight from disk (`frontend/index.html`): with no
backend it falls back to a static snapshot in `js/demo.js` and shows a **Demo data**
badge. Predictions are disabled in that mode, by design.

---

## 4. API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Status, dataset rows, model availability |
| GET | `/api/stations` | 27 stations with coordinates and counts |
| GET | `/api/stations/latest` | Latest observation per station in the window |
| GET | `/api/overview` | KPIs, trends, distributions, hotspots, recent rows |
| GET | `/api/air-quality` | Pollutant analytics (`?pollutant=PM25|PM10|NO2|SO2`) |
| GET | `/api/noise` | Noise KPIs, trend, comparison, correlation |
| GET | `/api/observations` | Paged, filtered, sorted records |
| GET | `/api/observations/export` | CSV of every matching record |
| GET | `/api/data-quality` | Missing values, duplicates, coordinate validity, coverage |
| GET | `/api/model/info` | Algorithm, features, hyperparameters, versions, leakage note |
| GET | `/api/model/metrics` | Model comparison, classification report, confusion matrix, importances |
| POST | `/api/predict` | Single AQI prediction |
| GET | `/api/predictions/history` | Session prediction log |

Shared query parameters on the analytics endpoints: `start`, `end` (`YYYY-MM-DD`),
`stations` (comma-separated names), `line`, `granularity` (`daily|weekly|monthly`).

Example prediction:

```bash
curl -X POST http://127.0.0.1:8000/api/predict -H 'content-type: application/json' -d '{
  "station": "Kurla", "date": "2023-12-31",
  "pm25": 88.4, "pm10": 214.6, "no2": 71.3, "so2": 19.8, "noise_dba": 76.2
}'
```

---

## 5. The model

Loaded from the artifacts in `models/`, produced by `src/train.py`, which is the
notebook's pipeline in script form: same 14 features, same 80/20 split
(`random_state=42`), same `StandardScaler`, same four estimators, best-by-R² selection.

| Model | MAE | MSE | RMSE | R² |
|---|---|---|---|---|
| **Random Forest** (selected) | 0.569 | 3.207 | 1.791 | 0.997993 |
| Gradient Boosting | 1.139 | 3.328 | 1.824 | 0.997918 |
| XGBoost | 0.909 | 3.582 | 1.893 | 0.997759 |
| Linear Regression | 4.599 | 37.155 | 6.096 | 0.976752 |

Feature order: `Latitude, Longitude, Hour, Month, DayOfWeek, PM25, PM10, NO2, SO2,
Noise_Level_dBA, Line_encoded, Station_encoded, AQI_rolling_3, PM25_rolling_3`.
Target: `AQI_value`.

**Read this before quoting the scores.** `AQI_rolling_3` is a three-observation trailing
mean of the target and is part of the trained feature set. It is retained because the
model was trained with it, but it makes the target partly visible to the model, so the
R² above is optimistic and the split is random rather than chronological. The API
returns this caveat with every prediction, and the About Model page documents it in
full. The model is a nowcast of the index from concurrent readings — it was never
trained or validated to forecast future AQI.

---

## 6. Project structure

```
mumbai-aqi-noise/
├── backend/
│   ├── main.py                 FastAPI app, static mount, error handling
│   ├── routes/                 health, analytics, model (+ deps)
│   ├── services/               datastore, analytics aggregations, prediction history
│   ├── ml/                     model_loader, predictor
│   ├── schemas/                request/response models
│   └── utils/                  config, logging
├── frontend/
│   ├── index.html
│   ├── css/                    style, components, responsive
│   ├── js/                     app + one module per view + demo snapshot
│   └── assets/vendor/          Chart.js, Leaflet, Lucide (vendored, works offline)
├── data/
│   ├── raw/Mumbai_AQI_Noise_Dataset.csv
│   └── processed/mumbai_aqi_noise_clean.csv
├── notebooks/AQI_NPI.ipynb     the original training notebook
├── src/                        data_loader, preprocessing, train
├── models/                     *.pkl artifacts
├── reports/metrics.json        metrics consumed by /api/model/metrics
├── tests/                      25 API, prediction and pipeline tests
├── requirements.txt
└── .env.example
```

---

## 7. Tests

```bash
pytest -q          # 25 passed
```

They cover endpoint contracts, filtering, pagination, sorting, CSV export shape, data
quality reporting, the model's feature order against its metadata, band/category
consistency, the leakage caveat being attached to every prediction, and rejection of
invalid inputs.

---

## 8. Notes and known limits

- **Map tiles** need internet access (CARTO/OpenStreetMap). Offline, markers still
  render on a blank canvas.
- **Vendored libraries** in `frontend/assets/vendor/` mean the UI itself needs no CDN.
- **Dadar** appears on both the Western and Central line. Analytics key on `Line / ID`
  (27 identities, 26 names); the model's station encoder cannot tell the two apart,
  because it was fitted on station names.
- **Prediction history** is in memory and resets when the API restarts.
- **Noise categories** follow the supplied dataset's bands, not zoning-based legal
  limits, because station zone classification is not part of the data.
- The CORS policy is wide open for local development — restrict it before deploying.
