"""Current conditions, forecasts and the daily series used by the models.

Providers: Google Weather (current conditions and forecast, when a key is
configured), OpenWeatherMap (current conditions, likewise) and Open-Meteo
(everything else, including the model inputs, and the fallback). When
Open-Meteo refuses or is down, MET Norway supplies weather and forecasts.
"""
import json
import logging
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

import numpy as np
import pandas as pd
from flask import current_app

from app.ai_engine.features import DAILY_VARIABLES, compute_normals, daily_frame
from app.services import metno
from app.services.http import UpstreamError, cache_get, cache_put, fetch_json
from app.models import iso, utcnow
from config import BASE_DIR
from ml_pipeline.sites import SITES

log = logging.getLogger(__name__)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FLOOD_URL = "https://flood-api.open-meteo.com/v1/flood"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
OWM_URL = "https://api.openweathermap.org/data/2.5/"
GOOGLE_URL = "https://weather.googleapis.com/v1/"

HISTORY_DAYS, FORECAST_DAYS = 92, 7
# Climatology saved with the app by ``python -m ml_pipeline.build_normals``.
NEPAL_NORMALS = BASE_DIR / "app" / "data" / "normals_nepal.json"
NORMAL_START, NORMAL_END = "2017-01-01", "2021-12-31"

WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle", 56: "Freezing drizzle",
    57: "Freezing drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
    67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Rain showers", 81: "Rain showers", 82: "Violent rain showers", 85: "Snow showers",
    86: "Snow showers", 95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}


def current_weather(lat: float, lon: float) -> dict:
    google, owm = (current_app.config[k] for k in ("GOOGLE_WEATHER_API_KEY", "OPENWEATHER_API_KEY"))
    result = None
    for name, key, loader in (("Google Weather", google, _google_current),
                              ("OpenWeatherMap", owm, _openweather_current)):
        if key and result is None:
            try:
                result = loader(lat, lon, key)
            except (UpstreamError, KeyError, IndexError, TypeError):
                log.warning("%s unavailable; falling back", name)
    if result is None:
        try:
            result = _openmeteo_current(lat, lon)
            result["fallback"] = bool(google or owm)
        except UpstreamError:
            result = metno.current(lat, lon)
            result["fallback"] = True
    result["air_quality"] = air_quality(lat, lon)
    return result


def _google(path: str, lat: float, lon: float, key: str, ttl: int, **extra):
    return fetch_json(GOOGLE_URL + path, {"key": key, "location.latitude": lat,
                                          "location.longitude": lon, **extra}, ttl=ttl)


def _google_current(lat: float, lon: float, key: str) -> dict:
    now, meta = _google("currentConditions:lookup", lat, lon, key, 600)
    return {
        "temperature": now["temperature"]["degrees"],
        "feels_like": now.get("feelsLikeTemperature", {}).get("degrees"),
        "humidity": now["relativeHumidity"],
        "rainfall": now.get("precipitation", {}).get("qpf", {}).get("quantity", 0.0),
        "wind_speed": now["wind"]["speed"]["value"],
        "wind_gusts": now["wind"].get("gust", {}).get("value"),
        "wind_direction": now["wind"].get("direction", {}).get("degrees"),
        "pressure": now["airPressure"]["meanSeaLevelMillibars"],
        "conditions": now["weatherCondition"]["description"]["text"], "weather_code": None,
        "observed_at": now["currentTime"], "source": "Google Weather",
        "data_kind": "current conditions", "fallback": False, **meta,
    }


def _google_forecast(lat: float, lon: float, key: str) -> dict:
    data, meta = _google("forecast/days:lookup", lat, lon, key, 1800,
                         days=FORECAST_DAYS, pageSize=FORECAST_DAYS)
    days = []
    for item in data["forecastDays"]:
        when = item["displayDate"]
        halves = [item.get(k, {}) for k in ("daytimeForecast", "nighttimeForecast")]
        rain = [h.get("precipitation", {}) for h in halves]
        days.append({
            "date": date(when["year"], when["month"], when["day"]).isoformat(),
            "conditions": halves[0].get("weatherCondition", {}).get("description", {}).get("text", "Unknown"),
            "temp_max": item["maxTemperature"]["degrees"], "temp_min": item["minTemperature"]["degrees"],
            "rainfall": round(sum(r.get("qpf", {}).get("quantity", 0) for r in rain), 1),
            "rain_probability": max(r.get("probability", {}).get("percent", 0) for r in rain),
            "wind_max": max(h.get("wind", {}).get("speed", {}).get("value", 0) for h in halves),
        })
    return {"days": days, "source": "Google Weather", "data_kind": "forecast", **meta}


def _openweather_current(lat: float, lon: float, key: str) -> dict:
    data, meta = fetch_json(OWM_URL + "weather",
                            {"lat": lat, "lon": lon, "units": "metric", "appid": key}, ttl=600)
    observed = datetime.fromtimestamp(data["dt"], timezone.utc).isoformat()
    return {
        "temperature": data["main"]["temp"], "feels_like": data["main"].get("feels_like"),
        "humidity": data["main"]["humidity"], "rainfall": data.get("rain", {}).get("1h", 0.0),
        "wind_speed": round(data["wind"]["speed"] * 3.6, 1), "pressure": data["main"]["pressure"],
        "wind_direction": data["wind"].get("deg"),
        "conditions": data["weather"][0]["description"].capitalize(), "observed_at": observed,
        "weather_code": None, "wind_gusts": None,
        "source": "OpenWeatherMap", "data_kind": "observed", "fallback": False, **meta,
    }


def _openmeteo_current(lat: float, lon: float) -> dict:
    data, meta = fetch_json(FORECAST_URL, {
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,"
                   "wind_speed_10m,wind_direction_10m,wind_gusts_10m,pressure_msl,weather_code",
    }, ttl=600)
    now = data["current"]
    return {
        "temperature": now["temperature_2m"], "feels_like": now["apparent_temperature"],
        "humidity": now["relative_humidity_2m"], "rainfall": now["precipitation"],
        "wind_speed": now["wind_speed_10m"], "pressure": now["pressure_msl"],
        "wind_direction": now.get("wind_direction_10m"),
        "conditions": WMO_CODES.get(now["weather_code"], "Unknown"),
        "weather_code": now["weather_code"], "wind_gusts": now.get("wind_gusts_10m"),
        "observed_at": now["time"], "timezone": data.get("timezone"),
        "source": "Open-Meteo", "data_kind": "current conditions (model analysis)", **meta,
    }


def air_quality(lat: float, lon: float) -> dict | None:
    try:
        data, meta = fetch_json(AIR_URL, {"latitude": lat, "longitude": lon,
                                          "current": "us_aqi,pm2_5,pm10"}, ttl=1800)
    except UpstreamError:
        return None
    now = data.get("current", {})
    if now.get("us_aqi") is None:
        return None
    return {"us_aqi": now["us_aqi"], "pm2_5": now.get("pm2_5"), "pm10": now.get("pm10"),
            "source": "Open-Meteo / CAMS", **meta}


def forecast(lat: float, lon: float) -> dict:
    key = current_app.config["GOOGLE_WEATHER_API_KEY"]
    if key:
        try:
            return _google_forecast(lat, lon, key)
        except (UpstreamError, KeyError, TypeError, ValueError):
            log.warning("Google Weather forecast unavailable; falling back to Open-Meteo")
    try:
        data, meta = fetch_json(FORECAST_URL, {
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": FORECAST_DAYS,
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                     "precipitation_probability_max,wind_speed_10m_max",
        }, ttl=1800)
    except UpstreamError:
        return metno.forecast(lat, lon, FORECAST_DAYS)
    daily = data["daily"]
    days = [{"date": day, "conditions": WMO_CODES.get(daily["weather_code"][i], "Unknown"),
             "temp_max": daily["temperature_2m_max"][i], "temp_min": daily["temperature_2m_min"][i],
             "rainfall": daily["precipitation_sum"][i],
             "rain_probability": daily["precipitation_probability_max"][i],
             "wind_max": daily["wind_speed_10m_max"][i]} for i, day in enumerate(daily["time"])]
    return {"days": days, "source": "Open-Meteo", "data_kind": "forecast", **meta}


def daily_series(lat: float, lon: float) -> tuple[pd.DataFrame, int, dict]:
    """Past ~3 months plus 7-day forecast; returns (frame, index of today, meta).

    From the backup source there are no past days, so the frame starts today and
    ``meta["provider"]`` names it.
    """
    try:
        data, meta = fetch_json(FORECAST_URL, {
            "latitude": lat, "longitude": lon, "timezone": "auto", "past_days": HISTORY_DAYS,
            "forecast_days": FORECAST_DAYS,
            "daily": ",".join([*DAILY_VARIABLES, "weather_code", "wind_gusts_10m_max"]),
        }, ttl=3600 * 3)  # the heaviest routine request; daily values change slowly
    except UpstreamError:
        frame, meta = metno.daily(lat, lon, FORECAST_DAYS)
        meta["provider"] = metno.SOURCE
        return frame.drop(columns="symbol"), 0, meta
    frame = daily_frame(data["daily"])
    # Used by the severe-weather rule only; not model features.
    for source, column in (("weather_code", "wcode"), ("wind_gusts_10m_max", "gust")):
        frame[column] = pd.to_numeric(pd.Series(data["daily"].get(source) or [None] * len(frame)),
                                      errors="coerce")
    meta["elevation"] = data.get("elevation")
    return frame, min(HISTORY_DAYS, len(frame) - 1), meta


def _nearby_site(lat: float, lon: float) -> str | None:
    for site in SITES:
        if abs(site["lat"] - lat) <= 0.05 and abs(site["lon"] - lon) <= 0.05:
            return site["key"]
    return None


@lru_cache(maxsize=2)
def _shipped_normals(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def river_cell(lat: float, lon: float) -> tuple[float, float]:
    """The neighbouring GloFAS cell carrying the most water (remembered)."""
    key = f"rivercell:{lat:.3f},{lon:.3f}"
    cached = cache_get(key)
    if cached:
        return tuple(cached.payload)
    offsets = (-0.1, -0.05, 0.0, 0.05, 0.1)
    points = [(round(lat + a, 3), round(lon + b, 3)) for a in offsets for b in offsets]
    data, _ = fetch_json(FLOOD_URL, {
        "latitude": ",".join(str(p[0]) for p in points),
        "longitude": ",".join(str(p[1]) for p in points),
        "daily": "river_discharge", "past_days": 90, "forecast_days": 1,
    }, ttl=86400)
    means = [np.mean([v for v in item["daily"]["river_discharge"] if v is not None] or [0])
             for item in data]
    best = points[int(np.argmax(means))]
    cache_put(key, list(best))
    return best


def river_discharge(lat: float, lon: float) -> pd.DataFrame:
    cell = river_cell(lat, lon)
    data, _ = fetch_json(FLOOD_URL, {
        "latitude": cell[0], "longitude": cell[1], "daily": "river_discharge",
        "past_days": HISTORY_DAYS, "forecast_days": FORECAST_DAYS,
    }, ttl=3600 * 3)
    daily = data["daily"]
    return pd.DataFrame({"date": pd.to_datetime(daily["time"]),
                         "discharge": pd.to_numeric(pd.Series(daily["river_discharge"]), errors="coerce")})


def normals(lat: float, lon: float) -> dict | None:
    """Monthly climatology: shipped for training sites, otherwise built once and cached."""
    path = current_app.config["DATA_DIR"] / "processed" / "normals.json"
    site = _nearby_site(lat, lon)
    if site and path.exists():
        shipped = _shipped_normals(str(path)).get(site)
        if shipped:
            return shipped

    if NEPAL_NORMALS.exists():
        saved = _shipped_normals(str(NEPAL_NORMALS)).get(f"{lat:.2f},{lon:.2f}")
        if saved:
            return saved

    key = f"normals:{lat:.2f},{lon:.2f}"
    cached = cache_get(key)
    if cached and utcnow() - cached.fetched_at < timedelta(days=180):
        return cached.payload
    try:
        data, _ = fetch_json(ARCHIVE_URL, {
            "latitude": lat, "longitude": lon, "start_date": NORMAL_START, "end_date": NORMAL_END,
            "timezone": "auto",
            "daily": "temperature_2m_max,precipitation_sum,soil_moisture_0_to_7cm_mean",
        }, ttl=86400 * 30, timeout=60)
        frame = daily_frame(data["daily"])
    except UpstreamError:
        return cached.payload if cached else None
    try:
        cell = river_cell(lat, lon)
        flow, _ = fetch_json(FLOOD_URL, {
            "latitude": cell[0], "longitude": cell[1], "daily": "river_discharge",
            "start_date": NORMAL_START, "end_date": NORMAL_END,
        }, ttl=86400 * 30, timeout=60)
        frame["discharge"] = pd.to_numeric(pd.Series(flow["daily"]["river_discharge"]), errors="coerce")
    except (UpstreamError, KeyError):
        log.info("No river discharge climatology for %.2f,%.2f", lat, lon)
    result = compute_normals(frame)
    cache_put(key, result)
    return result


def local_relief(lat: float, lon: float) -> float | None:
    """Height difference (m) within about 3 km, a simple terrain indicator."""
    step = 0.025
    points = [(lat + a * step, lon + b * step) for a in (-1, 0, 1) for b in (-1, 0, 1)]
    try:
        data, _ = fetch_json(ELEVATION_URL, {
            "latitude": ",".join(f"{max(-90, min(90, p[0])):.4f}" for p in points),
            "longitude": ",".join(f"{((p[1] + 180) % 360) - 180:.4f}" for p in points),
        }, ttl=86400 * 90)
        heights = [h for h in data["elevation"] if h is not None]
        return float(max(heights) - min(heights)) if heights else None
    except (UpstreamError, KeyError):
        return None


def monthly_history(lat: float, lon: float, years: int) -> tuple[pd.DataFrame, dict]:
    """Daily archive for the last complete ``years`` years plus this year.

    The last good answer is also saved per place, because the request (and so
    its cache entry) changes with the date and would otherwise be lost daily.
    """
    today = date.today()
    key = f"history:{lat:.2f},{lon:.2f},{years}"
    try:
        data, meta = fetch_json(ARCHIVE_URL, {
            "latitude": lat, "longitude": lon, "timezone": "auto",
            "start_date": f"{today.year - years}-01-01", "end_date": str(today - timedelta(days=6)),
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
        }, ttl=86400, timeout=60)
    except UpstreamError:
        saved = cache_get(key)
        if not saved:
            raise
        return daily_frame(saved.payload), {"fetched_at": iso(saved.fetched_at), "stale": True}
    if not meta["stale"]:
        cache_put(key, data["daily"])
    return daily_frame(data["daily"]), meta
