<div align="center">

# 🌏 AI Climate Guardian

**Smart disaster prediction and early warning for Nepal and beyond**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-backend-000000?logo=flask&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-ML-F7931E?logo=scikitlearn&logoColor=white)
![CesiumJS](https://img.shields.io/badge/CesiumJS-3D%20globe-6CADDF)

[Features](#-features) • [Quick start](#-quick-start) • [How it works](#-how-hazards-are-assessed) •
[Configuration](#-configuration) • [API](#-rest-api) • [Limitations](#-limitations)

</div>

---

AI Climate Guardian is a Flask web application that monitors live weather, assesses seven natural
hazards, shows them on a 3D globe and raises early warnings for the places people follow.

> [!IMPORTANT]
> Risk levels are **estimates produced by this application**, not official warnings. In an emergency,
> follow your national weather service and disaster authority. In Nepal, that is the Department of
> Hydrology and Meteorology and the National Disaster Risk Reduction and Management Authority.

## ✨ Features

| | |
|---|---|
| 🌦️ **Live weather** | Current conditions, air quality and a 7-day forecast |
| 🧠 **Hazard assessment** | Flood, landslide, drought, storm, heatwave, forest fire and earthquake history |
| 🗺️ **3D risk map** | Filter by hazard and risk level; observed earthquakes, fires and official alerts |
| 🧭 **Impact planner** | Indicative impact zone, wind direction and a road route to a suggested town |
| 🚨 **Early warnings** | In-app notifications, with optional email and SMS |
| 📈 **Analytics** | Monthly, seasonal and yearly climate trends and risk distribution |
| 📄 **Reports** | Downloadable PDF risk report for any location |
| 🌐 **Multilingual guidance** | Safety measures in English, Hindi, Tamil and Spanish |
| 🔐 **Accounts** | General user and administrator roles |

## 🚀 Quick start

**Requirements:** Python 3.11 or newer and an internet connection. No API key is needed.

```powershell
# 1. Create a virtual environment
py -m venv .venv

# 2. Install dependencies
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Create the administrator account
.\.venv\Scripts\python.exe -m flask --app run create-admin

# 4. Start the application
.\.venv\Scripts\python.exe run.py
```

Then open **<http://127.0.0.1:5000>**.

<details>
<summary><b>macOS / Linux</b></summary>

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app run create-admin
.venv/bin/python run.py
```

</details>

**Good to know**

- The SQLite database is created automatically in `instance/`.
- There is no default password. Anyone who registers becomes a general user.
- The first risk scan of 29 monitored locations (21 in Nepal, 8 major cities elsewhere) starts a few
  seconds after launch.
- The 3D globe needs WebGL (CesiumJS from jsDelivr, imagery and terrain from Esri).

## 🧠 How hazards are assessed

| Hazard | Method | Basis |
|---|---|---|
| Landslide | Machine learning | NASA Global Landslide Catalog events in Nepal; flat terrain is set to Low |
| Forest fire | Machine learning | NASA MODIS fire detections in Nepal; limited to Moderate below 15 °C |
| Flood | Machine learning¹ | River discharge (GloFAS) as a proxy label |
| Extreme heatwave | Machine learning¹ | Heatwave definition applied to ERA5 reanalysis |
| Drought | Threshold rule | Rainfall compared with the local normal |
| Severe weather / storm | Threshold rule | Wind, gusts, heavy rain and thunderstorms |
| Earthquake | Historical record | USGS catalogue since 1950. **Never a prediction** |

¹ The flood and heatwave models are **not currently built**, so both use threshold rules. Run the
[machine learning pipeline](#-machine-learning-pipeline) to train them.

Every result states whether it is an ML or rule estimate, and lists any missing inputs. Rule
estimates have a level but no probability. Outside Nepal, all hazards use rules, because the models
were trained on Nepal only.

<details>
<summary><b>How levels, the risk index and alerts are defined</b></summary>

- **Levels:** Low, Moderate, High, Critical. Each model has its own cut-offs in `metrics.json`.
- **Climate risk index:** each hazard is placed on 0–1 (Moderate 0.25, High 0.50, Critical 0.75).
  The index is 100 × (0.6 × worst + 0.4 × mean of the worst three). Earthquake history is excluded.
- **Alerts:** raised at High or Critical, for USGS magnitude 5+ earthquakes within 300 km in the past
  24 hours, and for GDACS Orange or Red events within 500 km.

</details>

## 📊 Model performance

Test-set results, with 25 % of event locations held out:

| Model | Algorithm | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|:---:|:---:|:---:|:---:|:---:|
| Landslide | Logistic Regression | 0.78 | 0.61 | 0.90 | 0.73 | **0.90** |
| Forest fire | Logistic Regression | 0.85 | 0.74 | 0.84 | 0.79 | **0.90** |

Logistic Regression, Decision Tree, Random Forest and Gradient Boosting are compared by
cross-validated ROC-AUC. Scores rank how similar the weather is to past events; they are **not**
real-world probabilities. Full metrics, including confusion matrices, are in
[`trained_models/metrics.json`](trained_models/metrics.json).

## 🛰️ Data sources

| Label in the app | Meaning | Source |
|---|---|---|
| Current conditions | Observations or current model analysis | Google Weather or OpenWeatherMap (with key), else Open-Meteo |
| Forecast | Numerical weather prediction | Google Weather (with key), else Open-Meteo |
| Historical | Reanalysis archive | Open-Meteo (ERA5), USGS |
| Observed events | Earthquakes and fires | USGS; NASA FIRMS (with key) or NASA EONET |
| Official alert | Agency warnings | GDACS (UN / European Commission) |
| ML / Rule estimate | Produced by this application | `app/ai_engine` |

### When a source is unavailable

The application never invents data. It degrades in a labelled way:

- **Open-Meteo unavailable, nothing saved:** [MET Norway](https://api.met.no/) supplies weather and
  forecasts. It has no past days or soil moisture, so hazards use rules and drought reads "Unknown".
- **Free request limit reached (HTTP 429):** the service is left alone for a while. Historical charts
  and climate normals for new places return when the limit resets.
- **Any source unreachable:** the last saved response is shown and marked as cached.
- **Missing model or inputs:** rules are used, or the level reads "Unknown".

## 🧭 Impact planner

Found under **Risk Map**. It is a **planning preview, not live evacuation guidance**.

| Element | What it actually is |
|---|---|
| Radius | A fixed planning distance (flood and fire 5 km, landslide 2 km, storm 25 km). For earthquakes, a rough estimate from a recent quake's magnitude |
| Direction | The current wind, for fire and storms only |
| Destination | A nearby town outside the zone: higher ground for floods, not downwind for fire |
| Route | An OpenStreetMap road route from the public [OSRM](https://project-osrm.org/) demo server. It does not know about closures or damage |

Destinations and routes are available in Nepal only. For storms, earthquakes, heatwaves and drought,
the planner gives safety advice instead of a route.

## 🔧 Configuration

Copy `.env.example` to `.env`. Every value is optional, and keys stay on the server.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Session signing key (generated locally if empty) |
| `DATABASE_URL` | PostgreSQL connection (also `pip install psycopg2-binary`) |
| `GOOGLE_WEATHER_API_KEY` | Google current conditions and forecast |
| `OPENWEATHER_API_KEY` | OpenWeatherMap current conditions |
| `FIRMS_MAP_KEY` | NASA FIRMS satellite fire detections |
| `SMTP_*` | Email alerts |
| `TWILIO_*` | SMS alerts |
| `ALERT_SCAN_MINUTES` | Minutes between automatic scans (default 60, `0` = off) |
| `COOKIE_SECURE` | Set to `1` when served over HTTPS |

<details>
<summary><b>Setting up Google Weather</b></summary>

Create a Google Cloud API key with the **Weather API** enabled and billing set up, restrict the key to
that API, and add it to `.env`. Check Google's current pricing and free allowance first. Hazard
estimates still use Open-Meteo, which provides the soil moisture and history the models need.

</details>

## 🤖 Machine learning pipeline

```powershell
.\.venv\Scripts\python.exe -m ml_pipeline.collect      # download and label data
.\.venv\Scripts\python.exe -m ml_pipeline.eda          # exploratory report
.\.venv\Scripts\python.exe -m ml_pipeline.train        # train and select models
.\.venv\Scripts\python.exe -m ml_pipeline.evaluate     # print metrics
```

`collect` respects the free API limits, can take a long time and resumes if interrupted.

| Utility | Purpose |
|---|---|
| `python -m ml_pipeline.build_normals` | Save climate normals for monitored places |
| `python -m ml_pipeline.gazetteer` | Rebuild the Nepal place list and outlines |
| `python -m ml_pipeline.predict <lat> <lon>` | Assess a location from the command line |

## 🔌 REST API

Responses are `{"success": true, "data": …}` or `{"success": false, "error": "…"}`. Sign-in uses a
session cookie. Non-GET requests need an `X-CSRFToken` header from `GET /api/auth/csrf`.

<details>
<summary><b>View all endpoints</b></summary>

| Method and path | Purpose |
|---|---|
| `POST /api/auth/register`, `/login`, `/logout` | Accounts |
| `GET /api/weather/current?lat&lon` | Current conditions and air quality |
| `GET /api/weather/forecast?lat&lon` | 7-day forecast |
| `GET /api/locations/search?q` | Search places |
| `GET /api/locations/resolve?lat&lon` | Name a point |
| `GET /api/locations/boundaries` | Nepal outlines |
| `POST /api/disasters/predict` | Assess all hazards: `{lat, lon, name?, language?}` |
| `GET /api/disasters/predictions` | Latest stored estimates |
| `GET /api/disasters/alerts?mine=1&history=1` | Alerts |
| `GET /api/disasters/map` | Map layers |
| `GET /api/disasters/evacuation?lat&lon&hazard` | Impact planner |
| `GET /api/disasters/report?lat&lon` | PDF report |
| `POST /api/disasters/scan` | Scan now (admin) |
| `GET /api/analytics/historical?lat&lon&years`, `/overview` | Analytics |
| `GET, PATCH /api/user/profile`, `POST /api/user/password` | Profile |
| `GET, POST, DELETE /api/user/subscriptions` | Followed locations |
| `GET /api/user/notifications` | Notification history |
| `GET /api/admin/stats`, `/users`, `/datasets`, `/models` | Administration |

</details>

## 🔐 Security

Salted password hashing, HttpOnly SameSite cookies, CSRF protection, server-side role checks, rate
limiting, input validation, parameterised queries, escaped output, a Content Security Policy and
logging without secrets.

## 📁 Project structure

```text
├── app/              Flask application
│   ├── ai_engine/    Features, rules, inference, safety guidance
│   ├── routes/       REST API and pages
│   ├── services/     Weather, hazards, alerts, evacuation, reports
│   ├── models/       Database models
│   └── templates/, static/
├── ml_pipeline/      Data collection, training, evaluation
├── datasets/         Processed data, synthetic test sample, local cache
├── trained_models/   Model files and metrics
├── tests/            Offline pytest suite
├── config.py
└── run.py
```

## 🧪 Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The test suite runs without network access.

## 🚢 Deployment

`run.py` starts Flask's development server. For a public deployment:

- Serve `run:app` with a production WSGI server (`waitress-serve run:app` or `gunicorn run:app`)
  behind HTTPS, and set `SECRET_KEY` and `COOKIE_SECURE=1`.
- Use PostgreSQL and a shared `RATELIMIT_STORAGE_URI`.
- Schedule scans with `flask --app run scan`; the built-in scanner starts only with `python run.py`.
- Check each data provider's request limits and terms of use, including the OSRM demo server.

## 🚧 Limitations

- Flood labels are a proxy (modelled river flow), not surveyed flooding. Flash and urban floods are
  poorly captured.
- The landslide catalogue is incomplete and ends around 2016.
- Drought and storm thresholds have not been validated against Nepalese events.
- Gridded weather data (roughly 9 km or coarser) can miss sharp differences in mountain terrain.
- The forest fire model ignores fuel, vegetation and ignition sources.
- Models are trained on reanalysis data but run on forecasts, which adds error.
- Translated safety texts need native-speaker review. There is no Nepali text yet, and PDF reports are
  in English.
- Check that the Nepal outline (from geoBoundaries) matches the boundary you are required to show,
  for example the Limpiyadhura–Lipulekh–Kalapani area, before publishing the map.

## 🙏 Data credits

[Open-Meteo](https://open-meteo.com/) (CC BY 4.0; ERA5 and GloFAS from Copernicus) ·
[MET Norway](https://api.met.no/) (CC BY 4.0) · NASA Global Landslide Catalog, FIRMS, MODIS and EONET ·
USGS · GDACS · GeoNames (CC BY 4.0) · geoBoundaries (CC BY 4.0 / CC BY 3.0 IGO) ·
OpenStreetMap contributors and OSRM · Esri World Imagery and Elevation · CesiumJS
