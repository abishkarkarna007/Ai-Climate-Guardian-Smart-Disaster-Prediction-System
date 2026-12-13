"""MET Norway Locationforecast: the free, keyless backup for weather and forecasts.

Data © MET Norway, CC BY 4.0. It offers a forecast from now onwards only: no
past days and no soil moisture, so callers must not present it as equivalent.
"""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app.services.http import fetch_json

URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
SOURCE = "MET Norway"
SYMBOLS = {
    "clearsky": "Clear sky", "fair": "Mainly clear", "partlycloudy": "Partly cloudy", "cloudy": "Cloudy",
    "fog": "Fog", "lightrain": "Light rain", "rain": "Rain", "heavyrain": "Heavy rain",
    "lightsnow": "Light snow", "snow": "Snow", "heavysnow": "Heavy snow", "sleet": "Sleet",
}


def _series(lat: float, lon: float):
    data, meta = fetch_json(URL, {"lat": round(lat, 4), "lon": round(lon, 4)}, ttl=1800)
    return data, meta


def _symbol(step: dict) -> str:
    for key in ("next_1_hours", "next_6_hours", "next_12_hours"):
        if key in step["data"]:
            return step["data"][key]["summary"]["symbol_code"].split("_")[0]
    return ""


def _text(symbol: str) -> str:
    if "thunder" in symbol:
        return "Thunderstorm"
    return SYMBOLS.get(symbol.replace("showers", ""), "Showers" if "showers" in symbol else "Unknown")


def _code(symbol: str) -> int | None:
    """The WMO-style code the storm rule and the map effect understand."""
    for word, code in (("thunder", 95), ("snow", 73), ("fog", 45), ("rain", 63)):
        if word in symbol:
            return code
    return None


def _rain(step: dict) -> float:
    """Rain for this time step: hourly near the start, six-hourly later."""
    block = step["data"].get("next_1_hours") or step["data"].get("next_6_hours") or {}
    return block.get("details", {}).get("precipitation_amount", 0.0)


def current(lat: float, lon: float) -> dict:
    data, meta = _series(lat, lon)
    step = data["properties"]["timeseries"][0]
    now = step["data"]["instant"]["details"]
    symbol = _symbol(step)
    return {
        "temperature": now["air_temperature"], "feels_like": None,
        "humidity": now["relative_humidity"], "rainfall": _rain(step),
        "wind_speed": round(now["wind_speed"] * 3.6, 1), "wind_gusts": None,
        "wind_direction": now.get("wind_from_direction"),
        "pressure": now["air_pressure_at_sea_level"], "conditions": _text(symbol),
        "weather_code": _code(symbol), "observed_at": step["time"], "source": SOURCE,
        "data_kind": "current conditions (forecast model)", **meta,
    }


def daily(lat: float, lon: float, days: int) -> tuple[pd.DataFrame, dict]:
    """One row per day from today, in the internal daily-table columns."""
    data, meta = _series(lat, lon)
    offset = timedelta(hours=round(lon / 15))  # solar time stands in for the time zone
    grouped: dict = {}
    for step in data["properties"]["timeseries"]:
        when = datetime.fromisoformat(step["time"].replace("Z", "+00:00")) + offset
        grouped.setdefault(when.date(), []).append(step)

    rows = []
    for index, (day, steps) in enumerate(sorted(grouped.items())):
        if index and len(steps) < 3:  # a stub at the end of the range
            continue
        values = [s["data"]["instant"]["details"] for s in steps]
        symbols = [_symbol(s) for s in steps]
        codes = [c for c in map(_code, symbols) if c is not None]
        temps = [v["air_temperature"] for v in values]
        rows.append({
            "date": pd.Timestamp(day), "tmax": max(temps), "tmin": min(temps),
            "precip": round(sum(map(_rain, steps)), 1),
            "rh": float(np.mean([v["relative_humidity"] for v in values])),
            "wind": round(max(v["wind_speed"] for v in values) * 3.6, 1),
            "pressure": float(np.mean([v["air_pressure_at_sea_level"] for v in values])),
            "soil": np.nan, "gust": np.nan, "wcode": max(codes, default=0),
            "symbol": symbols[len(symbols) // 2],
        })
    coordinates = data["geometry"]["coordinates"]
    meta["elevation"] = coordinates[2] if len(coordinates) > 2 else None
    return pd.DataFrame(rows[:days]), meta


def forecast(lat: float, lon: float, days: int) -> dict:
    frame, meta = daily(lat, lon, days)
    meta.pop("elevation")
    return {"days": [{"date": r.date.date().isoformat(), "conditions": _text(r.symbol), "temp_max": r.tmax,
                      "temp_min": r.tmin, "rainfall": r.precip, "rain_probability": None, "wind_max": r.wind}
                     for r in frame.itertuples()],
            "source": SOURCE, "data_kind": "forecast", **meta}
