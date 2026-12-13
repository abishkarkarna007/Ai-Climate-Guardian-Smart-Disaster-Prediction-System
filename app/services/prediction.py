"""Gathers live inputs, runs the engine and stores the results."""
import logging
from datetime import date, timedelta

import pandas as pd
from flask import current_app

from app.ai_engine.engine import assess
from app.ai_engine.recommendations import guidance
from app.extensions import db
from app.models import Location, Prediction, iso, utcnow
from app.services import geo, history, weather
from app.services.http import UpstreamError

log = logging.getLogger(__name__)


def climate_risk_index(results: list[dict]) -> int | None:
    """0-100 over weather-driven hazards: 60 % worst, 40 % mean of the three worst.

    Earthquake history is left out: it is not a climate risk and never changes.
    """
    values = sorted((r["risk_fraction"] for r in results
                     if r.get("risk_fraction") is not None and r.get("hazard") != "earthquake"), reverse=True)
    if not values:
        return None
    top = values[:3]
    return round(100 * (0.6 * top[0] + 0.4 * sum(top) / len(top)))


def predict(location: Location, save: bool = True, language: str = "en") -> dict:
    lat, lon = location.latitude, location.longitude
    frame, today, meta = weather.daily_series(lat, lon)
    warnings = []
    try:
        frame = frame.merge(weather.river_discharge(lat, lon), on="date", how="left")
    except (UpstreamError, KeyError, ValueError):
        warnings.append("River discharge (water level) data unavailable.")
    climatology = weather.normals(lat, lon)
    if climatology is None:
        warnings.append("Local climatology unavailable; anomaly-based inputs are missing.")
    backup = meta.get("provider")
    if backup:
        warnings.append(f"Open-Meteo is unavailable, so this uses the {backup} forecast. It has no past "
                        "rainfall or soil moisture: multi-day rain totals start later in the week.")
    rules_only = f"The {backup} backup lacks the history the models need" if backup else \
        None if geo.in_nepal(lat, lon) else "The trained models learned from Nepal only"
    if meta.get("stale"):
        warnings.append(f"Weather source unreachable: using data cached at {meta['fetched_at']}.")

    results = assess(frame, today, lat, climatology, current_app.config["MODEL_DIR"],
                     weather.local_relief(lat, lon), rules_only=rules_only)
    data_dir = current_app.config["DATA_DIR"]
    results.append(history.earthquake_assessment(data_dir, lat, lon))
    records = history.local_records(data_dir, lat, lon)
    for result in results:
        result.setdefault("history", records.get(result["hazard"], []))
        result.update(guidance(result["hazard"], language))

    now = utcnow()
    if save:
        tmax = frame.iloc[today]["tmax"]
        _store(location, results, now, None if pd.isna(tmax) else float(tmax))
    return {"location": location.to_dict(), "generated_at": iso(now),
            "climate_risk_index": climate_risk_index(results), "predictions": results,
            "data": {"source": f"{backup} (backup forecast, CC BY 4.0); USGS earthquake catalogue" if backup else
                     "Open-Meteo (weather, soil moisture, GloFAS river flow); USGS earthquake catalogue",
                     "fetched_at": meta["fetched_at"], "stale": meta["stale"], "warnings": warnings},
            "disclaimer": "ML-generated risk estimates, not official warnings."}


def _store(location: Location, results: list[dict], now, tmax_today: float | None) -> None:
    # Keep one stored estimate per hazard per hour, and 90 days of history.
    recent = now - timedelta(hours=1)
    Prediction.query.filter(Prediction.location_id == location.id, Prediction.created_at > recent).delete()
    Prediction.query.filter(Prediction.created_at < now - timedelta(days=90)).delete()
    for result in results:
        target = result["target_date"]
        db.session.add(Prediction(
            location_id=location.id, hazard=result["hazard"], score=result["score"],
            level=result["level"], method=result["method"],
            target_date=date.fromisoformat(target) if target else None,
            details={"risk_fraction": result.get("risk_fraction"), "factors": result["factors"],
                     "completeness": result["data_completeness"], "history": result["history"],
                     "tmax_today": tmax_today}, created_at=now))
    db.session.commit()


def latest(location_id: int) -> list[Prediction]:
    """Most recent stored estimate per hazard for a location."""
    newest = (Prediction.query.filter_by(location_id=location_id)
              .order_by(Prediction.created_at.desc()).first())
    if not newest:
        return []
    return Prediction.query.filter_by(location_id=location_id, created_at=newest.created_at).all()
