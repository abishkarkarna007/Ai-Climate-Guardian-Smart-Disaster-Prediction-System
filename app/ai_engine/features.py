"""Feature engineering shared by the training pipeline and live inference.

Both sides call :func:`build_features` on a daily weather table, so a feature
can never be computed one way in training and another way in production.

Input columns (one row per consecutive day):
    date, tmax, tmin (deg C), precip (mm), rh (%), wind (km/h max),
    pressure (hPa, mean sea level), soil (m3/m3, 0-7 cm), discharge (m3/s, optional)
"""
import numpy as np
import pandas as pd

# Open-Meteo daily variable name -> internal column name.
DAILY_VARIABLES = {
    "temperature_2m_max": "tmax",
    "temperature_2m_min": "tmin",
    "precipitation_sum": "precip",
    "relative_humidity_2m_mean": "rh",
    "wind_speed_10m_max": "wind",
    "pressure_msl_mean": "pressure",
    "soil_moisture_0_to_7cm_mean": "soil",
}

HEAT_FLOOR_C = 30.0  # a "heatwave" day must also be at least this hot in absolute terms

_SEASON = ["month_sin", "month_cos", "abs_lat"]

FEATURES = {
    "flood": ["rain_1d", "rain_3d", "rain_7d", "rain_30d", "soil", "soil_7d", "rh",
              "discharge_ratio", "discharge_trend"] + _SEASON,
    "drought": ["rain30_ratio", "rain90_ratio", "tmax_anom_30d", "soil_30d", "soil_anom_30d",
                "rh_30d", "dry_days"],
    "landslide": ["rain_1d", "rain_3d", "rain_7d", "rain_30d", "soil", "soil_7d", "rh"] + _SEASON,
    "cyclone": ["pressure", "pressure_drop_1d", "pressure_drop_3d", "wind", "wind_3d",
                "rain_1d", "rain_3d", "rh"] + _SEASON,
    "heatwave": ["tmax", "tmin", "tmax_anom", "tmax_excess", "tmax_anom_3d", "rh", "pressure",
                 "soil", "rain_30d"] + _SEASON,
    "wildfire": ["tmax", "tmax_3d", "rh", "rh_7d", "wind", "rain_7d", "rain_30d", "dry_days",
                 "soil"] + _SEASON,
}


def daily_frame(daily: dict) -> pd.DataFrame:
    """Turn an Open-Meteo ``daily`` block into the internal daily table."""
    frame = pd.DataFrame({"date": pd.to_datetime(daily["time"])})
    for source, column in DAILY_VARIABLES.items():
        values = daily.get(source) or [None] * len(frame)
        frame[column] = pd.to_numeric(pd.Series(values), errors="coerce")
    if "river_discharge" in daily:
        frame["discharge"] = pd.to_numeric(pd.Series(daily["river_discharge"]), errors="coerce")
    return frame


def compute_normals(frame: pd.DataFrame) -> dict:
    """Monthly climatology of one location, used to express anomalies."""
    data = frame.copy()
    data["month"] = data["date"].dt.month
    data["rain_30d"] = data["precip"].rolling(30).sum()
    data["rain_90d"] = data["precip"].rolling(90).sum()
    normals = {"months": {}}
    for month, group in data.groupby("month"):
        normals["months"][str(month)] = {
            "tmax_mean": _clean(group["tmax"].mean()),
            "tmax_p95": _clean(group["tmax"].quantile(0.95)),
            "soil_mean": _clean(group["soil"].mean()),
            "rain30_mean": _clean(group["rain_30d"].mean()),
            "rain90_mean": _clean(group["rain_90d"].mean()),
        }
    if "discharge" in data and data["discharge"].notna().any():
        normals["discharge_p95"] = _clean(data["discharge"].quantile(0.95))
    return normals


def _clean(value):
    return None if pd.isna(value) else round(float(value), 4)


def _monthly(dates: pd.Series, normals: dict | None, key: str) -> pd.Series:
    if not normals:
        return pd.Series(np.nan, index=dates.index)
    table = {int(m): v.get(key) for m, v in normals["months"].items()}
    return pd.to_numeric(dates.dt.month.map(table), errors="coerce")


def _dry_days(precip: pd.Series, cap: int = 30) -> pd.Series:
    """Consecutive days (up to ``cap``) with under 1 mm of rain."""
    count, result = 0, []
    for value in precip:
        if pd.isna(value):
            result.append(np.nan)
            continue
        count = min(count + 1, cap) if value < 1.0 else 0
        result.append(count)
    return pd.Series(result, index=precip.index, dtype="float64")


def build_features(frame: pd.DataFrame, latitude: float, normals: dict | None = None) -> pd.DataFrame:
    """Compute every model feature for every day of ``frame``.

    Values that cannot be computed (short history, missing variable, no
    climatology) stay NaN; the models are trained to tolerate missing values.
    """
    data = frame.reset_index(drop=True)
    out = pd.DataFrame({"date": data["date"]})
    for column in ("tmax", "tmin", "precip", "rh", "wind", "pressure", "soil"):
        out[column] = data[column]
    for column in ("gust", "wcode"):  # severe-weather rule inputs, when the source gives them
        out[column] = data[column] if column in data else np.nan

    rain = data["precip"]
    out["rain_1d"] = rain
    for days in (3, 7, 30, 90):
        out[f"rain_{days}d"] = rain.rolling(days).sum()
    out["soil_7d"] = data["soil"].rolling(7).mean()
    out["soil_30d"] = data["soil"].rolling(30).mean()
    out["rh_7d"] = data["rh"].rolling(7).mean()
    out["rh_30d"] = data["rh"].rolling(30).mean()
    out["tmax_3d"] = data["tmax"].rolling(3).mean()
    out["wind_3d"] = data["wind"].rolling(3).max()
    out["pressure_drop_1d"] = data["pressure"].shift(1) - data["pressure"]
    out["pressure_drop_3d"] = data["pressure"].shift(3) - data["pressure"]
    out["dry_days"] = _dry_days(rain)

    month = data["date"].dt.month
    out["month_sin"] = np.sin(2 * np.pi * month / 12)
    out["month_cos"] = np.cos(2 * np.pi * month / 12)
    out["abs_lat"] = abs(latitude)

    dates = data["date"]
    tmax_mean = _monthly(dates, normals, "tmax_mean")
    out["tmax_anom"] = data["tmax"] - tmax_mean
    out["tmax_anom_3d"] = out["tmax_anom"].rolling(3).mean()
    out["tmax_anom_30d"] = out["tmax_anom"].rolling(30).mean()
    threshold = _monthly(dates, normals, "tmax_p95").clip(lower=HEAT_FLOOR_C)
    out["tmax_excess"] = data["tmax"] - threshold
    out["soil_anom_30d"] = out["soil_30d"] - _monthly(dates, normals, "soil_mean")
    out["rain30_ratio"] = out["rain_30d"] / (_monthly(dates, normals, "rain30_mean") + 1.0)
    out["rain90_ratio"] = out["rain_90d"] / (_monthly(dates, normals, "rain90_mean") + 1.0)

    p95 = (normals or {}).get("discharge_p95")
    if p95 and "discharge" in data:
        out["discharge_ratio"] = data["discharge"] / p95
        out["discharge_trend"] = (data["discharge"] - data["discharge"].shift(3)) / p95
    else:
        out["discharge_ratio"] = np.nan
        out["discharge_trend"] = np.nan
    return out


def heatwave_days(frame: pd.DataFrame, normals: dict) -> pd.Series:
    """Flag days belonging to a run of 3+ days at or above the local threshold.

    Threshold: the month's 95th percentile of daily maximum temperature, never
    lower than ``HEAT_FLOOR_C``.
    """
    threshold = _monthly(frame["date"], normals, "tmax_p95").clip(lower=HEAT_FLOOR_C)
    hot = (frame["tmax"] >= threshold).fillna(False)
    run_id = (hot != hot.shift()).cumsum()
    run_length = hot.groupby(run_id).transform("size")
    return hot & (run_length >= 3)
