# AeroSense — AI-Powered Urban Environmental Intelligence Platform

A full-stack environmental analytics application for Mumbai air quality and noise data: interactive dashboards, a geospatial explorer, a dataset workbench, a trained AQI estimation model, an experimental next-day forecaster, and a CPCB AQI calculation engine.

**Stack:** FastAPI · pandas · scikit-learn · vanilla JavaScript · Chart.js · Leaflet

---

## Table of Contents

1. [Overview](#1-overview)
2. [Modules](#2-modules)
3. [Architecture](#3-architecture)
4. [Dataset](#4-dataset)
5. [Machine Learning](#5-machine-learning)
6. [CPCB AQI Calculation Engine](#6-cpcb-aqi-calculation-engine)
7. [Prediction Workspace](#7-prediction-workspace)
8. [API Reference](#8-api-reference)
9. [Project Structure](#9-project-structure)
10. [Prerequisites](#10-prerequisites)
11. [Installation and Setup](#11-installation-and-setup)
12. [Usage](#12-usage)
13. [Configuration](#13-configuration)
14. [Testing](#14-testing)
15. [Limitations and Responsible Use](#15-limitations-and-responsible-use)
16. [Troubleshooting](#16-troubleshooting)
17. [Contributing](#17-contributing)
18. [License](#18-license)
19. [Acknowledgements](#19-acknowledgements)

---

## 1. Overview

AeroSense turns station-level air quality and noise records into four kinds of output, kept deliberately separate throughout the interface:

| Kind | Example | Where |
|---|---|---|
| **Recorded** | A station's AQI, PM2.5, PM10, NO2, SO2, noise at a timestamp | Overview, Data Explorer, Geo Explorer |
| **Calculated** | Category bands, means, correlations, CPCB sub-indices | Air Quality, Noise, Scenario Simulator |
| **Estimated** | Random Forest output for a recorded observation | AQI Estimation panel |
| **Forecast** | One-day-ahead AQI from a separate model | Next-Day Forecast panel |

Every screen labels which of these it is showing. Estimated and forecast values are never presented as measurements.

**Dataset provenance:** the observation records are modelled values produced for this project, not instrument measurements from CPCB or MPCB monitoring stations. They are demonstration data.

---

## 2. Modules

| Module | Capability |
|---|---|
| **Overview** | KPI cards with previous-period comparison, AQI and noise trends (daily / weekly / monthly), category mix, pollutant averages, hotspot rankings, recent observations |
| **Air Quality** | Per-pollutant analytics for PM2.5, PM10, NO2 and SO2 — each charted in its own units — plus AQI trend, band frequency and station ranking |
| **Noise** | Arithmetic and energy-equivalent (Leq) means, trend, station comparison, loudness bands, AQI-vs-noise scatter with correlation and caveat |
| **Geo Explorer** | Leaflet map with AQI / noise / combined layers, station search, popups carrying every pollutant, and a legend |
| **ML Prediction** | Three-panel workspace: AQI Estimation, Next-Day Forecast, Scenario Simulator |
| **Data Explorer** | Search, band filters, column sorting, pagination, CSV export, data-quality panel, per-station coverage |
| **About Model** | Documentation for the estimation model, the forecaster and the CPCB engine — algorithm, features, split, metrics, importance, limitations |

---

## 3. Architecture

```text
Browser  (HTML · CSS · vanilla JS · Chart.js · Leaflet)
   │  fetch /api/*
   ▼
FastAPI
   ├── routes/analytics.py ──► services/analytics.py      pandas aggregation only
   ├── routes/model.py     ──► ml/predictor.py            estimation (same-day)
   │                       └─► ml/forecaster.py           forecasting (next-day)
   ├── routes/aqi.py       ──► services/aqi_engine.py     CPCB rules, no ML
   └── routes/health.py
                                 ▲
                       models/*.pkl (joblib)
                                 ▲
        src/train.py (estimation) · src/forecast.py (forecasting)
                                 ▲
                        data/processed/*.csv
```

Design rules enforced in the code:

- Aggregation never touches the model; inference never touches the aggregation layer.
- Feature construction lives in one function (`ml/predictor.build_feature_row`) so training and serving cannot drift apart.
- The CPCB engine is pure arithmetic and rejects noise as an input.

---

## 4. Dataset

**File:** `data/raw/Mumbai_AQI_Noise_Dataset.csv` → cleaned to `data/processed/mumbai_aqi_noise_clean.csv` by `src/train.py`.

| Property | Value |
|---|---|
| Observations | 2,484 |
| Station identities | 27 (`W-01…W-09`, `C-01…C-09`, `H-01…H-09`) |
| Distinct station names | 26 — *Dadar* exists on both the Western and Central line |
| Dates | 92 consecutive days, 2023-10-01 → 2023-12-31 |
| Rows per date | 27 (one per station identity) |
| Readings per station per day | 1, at that station's own reporting hour (07:00–09:00 IST) |
| Missing values | none |

### Handling Rules

- `Line / ID` and `Line` are identifiers and are never treated as measurements.
- Timestamps are kept as IST wall-clock time; no timezone conversion is applied.
- Missing values are reported, never filled with zero. The model's median imputation happens only inside the feature pipeline and is documented on the About Model page.
- Record key is `Station name + Timestamp_IST`; duplicates are flagged, not silently dropped.
- Coordinates are validated to `[-90, 90] × [-180, 180]`; invalid rows are counted in `/api/data-quality` and excluded from the map.
- Because each station reports once per day, there is no hourly series and no day/night split.

---

## 5. Machine Learning

### 5.1 AQI Estimation Model — `models/best_aqi_model.pkl`

The original model from `notebooks/AQI_NPI.ipynb`, preserved unchanged.

| Property | Value |
|---|---|
| Algorithm | `RandomForestRegressor` |
| Hyperparameters | `n_estimators=200`, `random_state=42` |
| Target | `AQI_value` |
| Features | 14, fixed order (below) |
| Preprocessing | `StandardScaler`, fitted on the training split only |
| Split | random 80/20, `random_state=42` — 1,987 train / 497 test |
| Artifacts | `best_aqi_model.pkl`, `aqi_scaler.pkl`, `le_line.pkl`, `le_station.pkl`, `le_aqi_cat.pkl`, `le_noise_cat.pkl` |

**Feature order**

```text
Latitude, Longitude, Hour, Month, DayOfWeek, PM25, PM10, NO2, SO2,
Noise_Level_dBA, Line_encoded, Station_encoded, AQI_rolling_3, PM25_rolling_3
```

**Held-out test performance**

| Model | MAE | MSE | RMSE | R² |
|---|---|---|---|---|
| **Random Forest** (selected) | 0.569 | 3.207 | 1.791 | 0.997993 |
| Gradient Boosting | 1.139 | 3.328 | 1.824 | 0.997918 |
| XGBoost | 0.909 | 3.582 | 1.893 | 0.997759 |
| Linear Regression | 4.599 | 37.155 | 6.096 | 0.976752 |

Category agreement on the same split: accuracy 0.994 (macro F1 0.996).

**What it actually does — and does not do.** The target is the AQI of the *same day* the inputs describe. `AQI_rolling_3` is a trailing mean of AQI that includes recent readings, so the target is partly visible in the inputs. The model therefore estimates the current index from concurrent readings; it is not a forecaster, and the API returns this caveat with every prediction. The high R² reflects that overlap, not predictive skill on unseen days.

**Serving contract.** Lag features are rebuilt from observations *strictly before* the requested date. A station's first day has no earlier reading, so it is not predictable and the API returns 422 with an explanation.

### 5.2 Next-Day Forecasting Model — `models/forecast_model.pkl`

A separate model, built because the estimation model cannot forecast. Trained by `src/forecast.py`.

| Property | Value |
|---|---|
| Algorithm | `RandomForestRegressor` |
| Hyperparameters | `n_estimators=300`, `min_samples_leaf=2`, `random_state=42` |
| Target | AQI of day *t*, predicted from observations up to day *t−1* |
| Horizon | 1 day |
| Features | 13: `aqi_lag1…3`, `aqi_roll3`, `aqi_roll7`, `pm25_lag1`, `pm10_lag1`, `no2_lag1`, `so2_lag1`, `noise_level_dba_lag1`, `station_encoded`, `day_of_week`, `month` |
| Split | **chronological** — train 2023-10-08 → 12-05, validation 12-06 → 12-18, test 12-19 → 12-31 |
| Usable rows | 2,295 (lags consume the first days of each station) |

All rolling features are shifted before rolling, so no value from the forecast day enters the input vector.

**Evaluation against two baselines**

| Model | Val MAE | Val R² | Test MAE | Test RMSE | Test R² |
|---|---|---|---|---|---|
| Random Forest (forecast) | 22.02 | 0.346 | 15.47 | 22.86 | 0.677 |
| Persistence — yesterday's AQI | 23.88 | 0.193 | **13.75** | 19.55 | 0.764 |
| 3-day moving average | 26.30 | 0.115 | 18.34 | 24.86 | 0.618 |

The forecaster beats the naive baseline on validation but **not** on the held-out block. It is therefore labelled experimental in the API and the UI, shown next to both baselines, and never presented with an accuracy claim.

### 5.3 About Model Page

Renders the real artifacts and metrics above: algorithm and hyperparameters, feature list, split boundaries, comparison table, impurity-based feature importance, actual-vs-predicted scatter, residual plot, confusion matrix, and a limitations section that states the leakage and the split's shortcomings. Values come from `/api/model/info`, `/api/model/metrics` and `/api/model/forecast-info` — nothing is hardcoded in the frontend.

---

## 6. CPCB AQI Calculation Engine

`backend/services/aqi_engine.py` — rule-based, no machine learning, no noise input.

- CPCB (2014) breakpoint tables for eight pollutants: PM2.5, PM10, NO2, SO2, CO, O3, NH3, Pb.
- Each concentration is converted to a sub-index by linear interpolation inside its band.
- The index is the **maximum** sub-index; the pollutant that produced it is reported as dominant.
- Only supplied pollutants receive a sub-index. Anything absent is listed in `pollutants_missing`, and `complete_cpcb_index` is `false` whenever fewer than eight are present — which is always the case here, since the dataset carries four.

Every response carries the caveats that the result is a **partial** index and that a single morning reading is not a 24-hour average.

Used by:

- `POST /api/aqi/calculate` — ad-hoc concentrations.
- `POST /api/aqi/scenario` — hypothetical concentrations against a recorded baseline.

---

## 7. Prediction Workspace

`frontend/js/predictions.js` with three panels under one tab strip.

### A. AQI Estimation

Station selector (by `Line / ID`, so the two Dadar stations stay distinct) → historical date selector → the observation is retrieved from the dataset → the model runs on it.

Displays recorded AQI, estimated AQI, absolute and signed error, category, the derived lag inputs, and the leakage warning. Below it: historical AQI trend with the selected day marked, actual-vs-predicted scatter for the whole station, four pollutant sparklines, signed-error histogram (in-sample), and a station-comparison bar with the current station highlighted.

No manual pollutant entry anywhere — the previous form was removed.

### B. Next-Day Forecast

Station selector → forecast origin (defaults to the latest observation; any date with at least seven prior observations) → one-day forecast.

Displays forecast date, origin date, predicted AQI and category, change against the last recorded value, the lag features used, the evaluation table with both baselines, a history-and-forecast chart (solid line for recorded, dashed for forecast), and the caveats.

### C. Scenario Simulator

Baseline observation plus four sliders (PM2.5, PM10, NO2, SO2). Each move recomputes the CPCB index for the hypothetical concentrations and shows base versus scenario AQI, the change, the dominant pollutant, the resulting category, and a per-pollutant sub-index breakdown.

Disclaimers are shown inline: this is arithmetic on hypothetical inputs, not a measurement, a model prediction or a policy forecast; real air quality does not respond proportionally to a single-pollutant cut; and only four of the eight CPCB pollutants are available.

---

## 8. API Reference

Base URL `/api`. Interactive docs at `/docs`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Status, dataset rows, model availability |
| GET | `/stations` | 27 station identities with coordinates and counts |
| GET | `/stations/{station}/history` | Full observation history for one identity (`W-03`, `C-03`) or name |
| GET | `/stations/latest` | Latest observation per station in the window |
| GET | `/overview` | KPIs, trends, distributions, hotspots, recent rows |
| GET | `/air-quality` | Pollutant analytics (`?pollutant=PM25\|PM10\|NO2\|SO2`) |
| GET | `/noise` | Noise KPIs, trend, comparison, AQI correlation |
| GET | `/observations` | Paged, filtered, sorted records |
| GET | `/observations/export` | CSV of every matching record |
| GET | `/data-quality` | Missing values, duplicates, coordinate validity, coverage |
| GET | `/model/info` | Estimation model card |
| GET | `/model/metrics` | Model comparison, classification report, confusion matrix, importances |
| GET | `/model/forecast-info` | Forecast model card: features, split, baselines, caveats |
| GET | `/model/forecast-support` | Whether the estimation model can offer a forecast interface |
| POST | `/model/estimate` | `{station_id, date}` → estimate a recorded observation |
| POST | `/model/forecast` | `{station_id, origin_date?}` → next-day forecast |
| GET | `/model/residuals` | `?station=` → in-sample predicted vs recorded across a station |
| POST | `/predict` | Free-input prediction, for callers supplying their own concentrations |
| GET | `/predictions/history` | Session prediction log |
| GET | `/aqi/breakpoints` | CPCB tables used by the engine |
| POST | `/aqi/calculate` | Sub-indices and index for supplied pollutants |
| POST | `/aqi/scenario` | Hypothetical concentrations vs a recorded baseline |

**Shared filters** on the analytics endpoints: `start`, `end` (`YYYY-MM-DD`), `stations` (comma-separated names), `line`, `granularity` (`daily|weekly|monthly`).

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/model/estimate \
  -H 'content-type: application/json' \
  -d '{"station_id": "H-05", "date": "2023-12-31"}'
```

---

## 9. Project Structure

```text
aerosense/
├── backend/
│   ├── main.py                  FastAPI app, lifespan, static mount, error handling
│   ├── routes/                  health, analytics, model, aqi, deps
│   ├── services/                datastore, analytics, aqi_engine, predictions
│   ├── ml/                      model_loader, predictor, forecaster
│   ├── schemas/                 request and response models
│   └── utils/                   config, logging
├── frontend/
│   ├── index.html
│   ├── css/                     style, components, responsive
│   ├── js/                      app + one module per view + demo snapshot
│   └── assets/vendor/           Chart.js, Leaflet, Lucide (vendored, no CDN needed)
├── data/
│   ├── raw/Mumbai_AQI_Noise_Dataset.csv
│   └── processed/mumbai_aqi_noise_clean.csv
├── notebooks/AQI_NPI.ipynb      original training notebook
├── src/                         data_loader, preprocessing, train, forecast
├── models/                      estimation and forecast artifacts, model metadata
├── reports/                     metrics.json, forecast_metrics.json
├── tests/                       API, prediction, pipeline, engine tests
├── requirements.txt
├── .env.example
└── README.md
```

---

## 10. Prerequisites

Ensure the following software is installed before setting up AeroSense:

| Requirement | Version / Details |
|---|---|
| Python | 3.10+ (developed on 3.12) |
| pip | Python package installer |
| Git | For cloning and version control |
| Node.js | Optional; used only for the syntax check |
| Browser | Modern browser with JavaScript enabled |

**Note:** Node.js is not required to run the main application.

---

## 11. Installation and Setup

### 11.1 Clone the Repository

```bash
git clone <REPOSITORY_URL>
cd aerosense
```

Replace `<REPOSITORY_URL>` with the actual repository URL.

### 11.2 Create a Virtual Environment

**Linux / macOS**

```bash
python -m venv .venv
source .venv/bin/activate
```

**Windows**

```bash
python -m venv .venv
.venv\Scripts\activate
```

### 11.3 Install Dependencies

```bash
pip install -r requirements.txt
```

### 11.4 Generate Model Artifacts

Run the training scripts from the project root:

```bash
python src/train.py
python src/forecast.py
```

- `src/train.py` generates the estimation artifacts and processed dataset.
- `src/forecast.py` generates the forecast artifacts and `reports/forecast_metrics.json`.

### 11.5 Start the Application

```bash
uvicorn main:app --app-dir backend --port 8000
```

Run this command from the project root. The `--app-dir backend` argument ensures that backend modules resolve correctly.

---

## 12. Usage

Once the application is running, open it in your browser:

| Resource | URL |
|---|---|
| AeroSense Application | http://127.0.0.1:8000 |
| Interactive API Documentation | http://127.0.0.1:8000/docs |
| API Health Check | http://127.0.0.1:8000/api/health |

### Main Workflow

1. Open the Overview dashboard to inspect the environmental indicators.
2. Explore pollutant-specific trends in the Air Quality module.
3. Compare station-level noise patterns in the Noise module.
4. Use Geo Explorer to examine the geographical distribution of observations.
5. Open ML Prediction to access AQI estimation, next-day forecasting and scenario simulation.
6. Use Data Explorer to filter, inspect and export observations.
7. Visit About Model to review the algorithms, evaluation metrics and model limitations.

### Offline Mode

Opening `frontend/index.html` directly works: with no backend the UI falls back to a static snapshot in `js/demo.js` and shows a **Demo data** badge. Predictions are disabled in that mode by design.

---

## 13. Configuration

AeroSense supports configuration through environment variables.

1. Locate `.env.example` in the project root.
2. Create a copy named `.env`.
3. Update the values according to your local environment.

```bash
cp .env.example .env
```

The application defaults need no configuration. The `.env.example` file is the source of truth for the supported configuration keys and their expected values.

Configuration can be used to relocate:

- Dataset paths
- Model artifact paths
- Reports paths

Do not commit secrets, credentials or machine-specific configuration to version control.

---

## 14. Testing

Run the test suite from the project root:

```bash
pytest -q
```

Expected result for the documented test suite: **47 passed**.

### Test Coverage

- **API contracts** — health, stations, overview shape and filters, bad date ranges, pollutant switching, noise means and caveats, pagination, sorting, CSV export shape, data-quality reporting, latest-per-station uniqueness.
- **Estimation** — station identity resolution, Dadar W-03 vs C-03 kept separate, feature order matching the saved model metadata, lag features excluding the target day, 404 on missing dates, 422 on the first day, prediction and actual reported separately.
- **Forecasting** — next-day date arithmetic, features built only from observations at or before the origin, refusal on insufficient history, chronological split ordering, baseline comparison present, estimation model untouched.
- **CPCB engine** — sub-index interpolation at band boundaries, max-sub-index rule, partial index declaration, empty input rejection, scenario delta and disclaimers.
- **Pipeline integrity** — dataset schema, complete station × date coverage, category bands consistent with AQI values, no duplicates, encoders covering every station.

---

## 15. Limitations and Responsible Use

### Data

- Three months of daily records (one winter quarter); no monsoon or summer behaviour.
- One morning reading per station per day — no hourly dynamics, no day/night noise split.
- Station coverage is limited to the 27 recorded identities; nothing outside their coordinates.
- The records are modelled demonstration data, not instrument measurements.

### Estimation Model

- `AQI_rolling_3` carries recent AQI into the inputs, so the target is partly visible; the reported R² is optimistic and must not be read as forecasting skill.
- The split is random rather than chronological, so neighbouring days of the same station appear in both train and test.
- The station encoder was fitted on station *names*, so the two Dadar identities share one encoding; only the retrieved records distinguish them.
- Median imputation means the model has never been tested on partially missing inputs.

### Forecasting Model

- One-day horizon only; no hourly or multi-day forecast is offered or implied.
- The forecaster did not beat the previous-day baseline on the held-out block.
- No meteorology (wind, mixing height, humidity), which drives Mumbai's winter inversions.
- An 11-day test block is thin evidence for any generalisation claim.

### CPCB Engine

- Four of eight CPCB pollutants; results are a partial index.
- A single morning reading is not a 24-hour average, which the breakpoints assume.

### Scenario Simulator

- Arithmetic on hypothetical inputs. Real air quality responds to emissions, meteorology and chemistry together; a single-pollutant cut does not produce a proportional AQI change.

### Deployment

- CORS is open for local development; restrict it before deploying.
- Prediction history is in memory and resets with the API process.
- Map tiles require internet access; markers still render without them.

**Responsible-use note:** AeroSense is an academic and demonstration project. Its model outputs and demonstration data should not be used as official public-health measurements, regulatory assessments or emergency decisions.

---

## 16. Troubleshooting

### Dependency Installation Errors

Ensure that the virtual environment is activated and that the Python version meets the project's requirements.

```bash
python --version
pip install -r requirements.txt
```

### Backend Import Errors

Start Uvicorn from the project root and include the backend application directory:

```bash
uvicorn main:app --app-dir backend --port 8000
```

### Missing Model Artifacts

If model files are unavailable, generate them using:

```bash
python src/train.py
python src/forecast.py
```

Check that the generated files are present in the expected `models/` and `reports/` directories.

### Dataset Not Found

Verify that the raw dataset exists at:

```text
data/raw/Mumbai_AQI_Noise_Dataset.csv
```

Also verify that any custom dataset path configured in `.env` is correct.

### Predictions Unavailable in Offline Mode

Predictions require the backend API and model artifacts. Opening the frontend HTML file directly only enables the static demo snapshot.

### Map Tiles Not Loading

Map tiles require an internet connection. The station markers can still render without the tile layer.

---

## 17. Contributing

Contributions, bug reports and suggestions are welcome.

Before submitting a change:

1. Check existing issues to avoid duplicate work.
2. Keep changes focused on a specific improvement or bug.
3. Follow the existing backend and frontend module structure.
4. Avoid introducing undocumented APIs or unsupported dependencies.
5. Add or update tests for changed functionality.
6. Run the test suite before submitting your changes.

```bash
pytest -q
```

### Suggested Contribution Areas

- Improving chronological model validation.
- Exploring additional forecasting features.
- Improving dataset quality checks.
- Enhancing API test coverage.
- Improving accessibility and responsive behaviour.
- Adding support for verified environmental data sources.

For substantial changes, discuss the proposed approach in an issue before implementation.

---

## 18. License

**License: Not yet specified.**

A license must be selected and added to the repository before others can clearly determine the permissions and restrictions for using, modifying or redistributing this project.

If a license is selected, add the corresponding `LICENSE` file and update this section.

---

## 19. Acknowledgements

AeroSense builds upon the following open-source technologies and environmental standards:

- **FastAPI** — backend API framework.
- **pandas** — data manipulation and analysis.
- **scikit-learn** — machine learning models and preprocessing.
- **Chart.js** — interactive data visualizations.
- **Leaflet** — interactive geospatial maps.
- **CPCB** — reference framework for AQI breakpoint calculations.

---

*AeroSense — built with FastAPI, scikit-learn, pandas and vanilla JavaScript.*
