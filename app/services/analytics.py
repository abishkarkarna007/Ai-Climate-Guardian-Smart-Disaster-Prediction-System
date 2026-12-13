"""Historical climate statistics and risk distribution."""
from collections import Counter
from datetime import date

import pandas as pd

from app.models import Alert
from app.services import hazards, locations, weather
from app.services.prediction import latest

HEAVY_RAIN_MM = 64.5


def historical(lat: float, lon: float, years: int = 8) -> dict:
    frame, meta = weather.monthly_history(lat, lon, years)
    frame = frame.dropna(subset=["tmax", "precip"]).copy()
    frame["year"], frame["month"] = frame["date"].dt.year, frame["date"].dt.month
    frame["tmean"] = (frame["tmax"] + frame["tmin"]) / 2

    monthly = frame.groupby(["year", "month"]).agg(temp=("tmean", "mean"), rain=("precip", "sum")).reset_index()
    seasonal = monthly.groupby("month").agg(temp=("temp", "mean"), rain=("rain", "mean")).reset_index()
    hot_mark = max(float(frame["tmax"].quantile(0.95)), 30.0)
    yearly = frame.groupby("year").agg(
        temp=("tmean", "mean"), rain=("precip", "sum"),
        heavy_rain_days=("precip", lambda s: int((s >= HEAVY_RAIN_MM).sum())),
        hot_days=("tmax", lambda s: int((s >= hot_mark).sum())), days=("tmax", "size")).reset_index()

    complete = [int(y) for y in yearly["year"] if y < date.today().year]
    quakes = {str(y): hazards.earthquake_count(lat, lon, y) for y in complete[-6:]}
    return {
        "source": "Open-Meteo historical archive (ERA5 reanalysis); earthquakes from USGS",
        "data_kind": "historical", "fetched_at": meta["fetched_at"], "stale": meta["stale"],
        "monthly": _records(monthly), "seasonal": _records(seasonal),
        "yearly": [dict(r, partial=r["year"] == date.today().year) for r in _records(yearly)],
        "hot_day_threshold": round(hot_mark, 1), "heavy_rain_threshold": HEAVY_RAIN_MM,
        "earthquakes_per_year": quakes,
    }


def _records(frame: pd.DataFrame) -> list[dict]:
    return [{k: (round(float(v), 2) if isinstance(v, float) else int(v)) for k, v in row.items()}
            for row in frame.to_dict("records")]


def overview() -> dict:
    """Current spread of risk levels over monitored locations, and alert counts."""
    distribution: dict[str, Counter] = {}
    for location in locations.monitored():
        for prediction in latest(location.id):
            distribution.setdefault(prediction.hazard, Counter())[prediction.level] += 1
    alerts = [a for a in Alert.query.all() if a.location and locations.is_supported(a.location)]
    return {
        "risk_distribution": {hazard: dict(counts) for hazard, counts in distribution.items()},
        "alerts_by_type": dict(Counter(a.hazard for a in alerts)),
        "alerts_by_severity": dict(Counter(a.severity for a in alerts if a.active)),
        "alerts_by_month": dict(sorted(Counter(a.created_at.strftime("%Y-%m") for a in alerts).items())),
    }
