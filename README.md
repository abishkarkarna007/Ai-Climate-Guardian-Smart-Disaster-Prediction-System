# AI Climate Guardian – Smart Disaster Prediction System

A Flask web application that monitors live environmental conditions, estimates the risk of six
natural hazards with separate machine-learning models, shows them on an interactive map and raises
early warnings for the places people follow.

> **Important:** the model outputs are *ML-generated risk estimates*, not official warnings. Always
> follow national meteorological and disaster-management authorities.

## Quick start (Windows PowerShell)

Requires Python 3.11 or newer and an internet connection. No API key is needed.

```powershell
py -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
```powershell
.\.venv\Scripts\python.exe -m flask --app run create-admin
```
```powershell
.\.venv\Scripts\python.exe run.py
```

Open <http://127.0.0.1:5000>. On macOS/Linux use `python3 -m venv .venv` and `.venv/bin/python`.

The SQLite database is created automatically in `instance/`. There is no default account or
password: `create-admin` makes the administrator, and anyone else registers as a general user.
The first risk scan of the monitored cities starts a few seconds after launch.

## What is in the dashboard

| Section | What it shows |
|---|---|
| Overview | Temperature, active alerts, high-risk regions, climate risk index, map, hazard levels, alerts, advice, trend |
| Live Weather | Current conditions, air quality, 7-day forecast |
| Disaster Predictions | Six hazard cards with score, level, explanation, missing data, safety measures (en/hi/ta/es), PDF report |
| Risk Map | Model risk markers, USGS earthquakes, fires, GDACS alerts, high-temperature zones, heatmap, click to assess |
| Historical Analytics | Monthly, seasonal and yearly climate, hazard-day counts, earthquake frequency, risk distribution |
| Alerts & Notifications | Active and past alerts, delivery history |
| Settings | Profile, language, email/SMS opt-in, followed locations, password |
| Administration | Users, model metrics, retraining, datasets (administrators only) |

## Data: what is observed, forecast, official or estimated

| Label in the app | Meaning | Source |
|---|---|---|
| Observed / current conditions | Measurements or current model analysis | OpenWeatherMap (if key) or Open-Meteo |
| Forecast | Numerical weather prediction | Open-Meteo |
| Historical | Reanalysis archive | Open-Meteo (ERA5), USGS counts |
| Observed events | Earthquakes, fires | USGS; NASA FIRMS (if key) or NASA EONET |
| Official alert | Agency warnings | GDACS (UN / European Commission) |
| ML estimate / Rule estimate | Produced by this application | `app/ai_engine` |

Earthquakes are **never predicted**, only reported.

### Fallback modes (always labelled in the UI)

- No OpenWeatherMap key or it fails → Open-Meteo.
- No FIRMS key → NASA EONET reported wildfire events.
- A source is unreachable → last cached response, marked as cached; with no cache, "unavailable".
- A model file is missing or unreadable → threshold rules, with a level but **no probability**.
- Inputs missing → listed on the hazard card; if core inputs are missing the level is "Unknown".

## Optional configuration

Copy `.env.example` to `.env`. It covers `DATABASE_URL` (PostgreSQL; also
`pip install psycopg2-binary`), `OPENWEATHER_API_KEY`, `FIRMS_MAP_KEY`, SMTP email, Twilio SMS and
the scan interval. Keys stay on the server; the browser only talks to this application.

## Machine learning pipeline

```powershell
.\.venv\Scripts\python.exe -m ml_pipeline.collect
```
```powershell
.\.venv\Scripts\python.exe -m ml_pipeline.eda
```
```powershell
.\.venv\Scripts\python.exe -m ml_pipeline.train
```
```powershell
.\.venv\Scripts\python.exe -m ml_pipeline.evaluate
```
```powershell
.\.venv\Scripts\python.exe -m ml_pipeline.predict 13.08 80.27
```

`collect` is only needed to rebuild the data: the processed datasets and trained models are
included. It respects the free API rate limits, can take a long time and resumes if interrupted.

| Stage | File |
|---|---|
| Collection | `ml_pipeline/collect.py` |
| Preprocessing, missing values | `ml_pipeline/preprocessing.py` |
| Feature engineering (shared with live inference) | `app/ai_engine/features.py` |
| Exploratory analysis | `ml_pipeline/eda.py` → `datasets/processed/eda_report.md` |
| Training and model selection | `ml_pipeline/train.py` |
| Evaluation | `ml_pipeline/evaluate.py`, `trained_models/metrics.json` |
| Serving | `app/ai_engine/engine.py`, `POST /api/disasters/predict` |

Logistic Regression, Decision Tree, Random Forest and Gradient Boosting
(`HistGradientBoostingClassifier`) are compared by cross-validated ROC-AUC on the training data.
XGBoost, TensorFlow and PyTorch are not used: on these small tabular datasets the scikit-learn
models are sufficient. Future weather comes from the Open-Meteo numerical forecast, so no separate
time-series model is trained.

### Test-set results

<!-- METRICS -->

### Limitations – please read before relying on a number

- **Flood** labels are a proxy (modelled river flow above its 95th percentile), not surveyed
  flooding. Urban drainage floods are poorly captured.
- **Heatwave** labels come from a definition applied to reanalysis data.
- **Drought** is learned from US Drought Monitor labels; elsewhere treat it as indicative.
- **Landslide** and **forest fire** are trained on event / non-event samples in a 1:2 ratio. Their
  scores rank how event-like the weather is and are *not* real-world probabilities. Reporting is
  uneven: fire events are mostly from the United States.
- Forest fire ignores fuel, vegetation and ignition; landslide terrain is only a flat-ground rule.
- Models are trained on reanalysis but run on forecast data, which adds error. Test scores describe
  the former; forecast-driven estimates will be worse, especially several days ahead.
- Hindi, Tamil and Spanish safety texts need review by native speakers. PDF reports are English.

### How the summary numbers are defined

- **Levels:** each model has its own Moderate/High/Critical cut-offs, stored in `metrics.json`.
- **Climate risk index:** each hazard is placed on 0–1 (Moderate .25, High .50, Critical .75);
  the index is 100 × (0.6 × worst + 0.4 × mean of the worst three).
- **Alerts:** raised at High or Critical; USGS M5+ within 300 km (24 h); GDACS Orange/Red within 500 km.

## REST API

All responses are `{"success": true, "data": …}` or `{"success": false, "error": "…"}`.
Sign-in uses a session cookie. Non-GET requests need the header `X-CSRFToken`
(from `GET /api/auth/csrf`).

| Method and path | Purpose |
|---|---|
| `POST /api/auth/register`, `/login`, `/logout` | Accounts |
| `GET /api/weather/current?lat&lon` | Current conditions and air quality |
| `GET /api/weather/forecast?lat&lon` | 7-day forecast |
| `GET /api/locations/search?q` | City and district search |
| `POST /api/disasters/predict` `{lat, lon, name?, language?}` | Run all hazard models |
| `GET /api/disasters/predictions` | Latest stored estimates |
| `GET /api/disasters/alerts?mine=1&history=1` | Alerts |
| `GET /api/disasters/map` | Map layers |
| `GET /api/disasters/report?lat&lon` | PDF report |
| `POST /api/disasters/scan` | Scan now (admin) |
| `GET /api/analytics/historical?lat&lon&years`, `/overview` | Analytics |
| `GET, PATCH /api/user/profile`, `POST /api/user/password` | Profile |
| `GET, POST, DELETE /api/user/subscriptions` | Followed locations |
| `GET /api/user/notifications` | Notification history |
| `GET /api/admin/stats`, `/users`, `/datasets`, `/models` | Administration |

## Security

Salted password hashing, HttpOnly SameSite cookies, CSRF tokens, role checks on the server, rate
limits, input validation, parameterised queries through SQLAlchemy, escaped output, a Content
Security Policy, and logging to `instance/app.log` without secrets.

## Project layout

```
app/            models/ routes/ services/ ai_engine/ utils/ templates/ static/
ml_pipeline/    collect, preprocessing, eda, train, evaluate, predict
datasets/       processed/ (training data), sample/ (synthetic, tests only), raw/ (cache, ignored)
trained_models/ one .joblib per hazard + metrics.json
tests/          pytest suite (runs offline)
config.py  run.py  requirements.txt
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Deployment notes

`run.py` starts Flask's development server. For a public deployment:

- Serve `run:app` with a production WSGI server (for example `waitress-serve run:app` on Windows,
  or `gunicorn run:app` on Linux) behind HTTPS, and set `SECRET_KEY` and `COOKIE_SECURE=1`.
- Use PostgreSQL and a shared `RATELIMIT_STORAGE_URI`.
- Run scans from a scheduler with `flask --app run scan` (the built-in scanner starts only with
  `python run.py`).
- Free tiers of the data providers have request limits and non-commercial terms; check them.

## Data credits

Open-Meteo (CC BY 4.0; ERA5 and GloFAS from Copernicus), NASA Global Landslide Catalog, NASA EONET
and FIRMS, NOAA IBTrACS, US Drought Monitor (NDMC, USDA, NOAA), USGS, GDACS, OpenStreetMap.
