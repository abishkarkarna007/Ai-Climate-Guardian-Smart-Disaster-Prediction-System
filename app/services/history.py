"""Historical disaster records: statistics of the past, never predictions."""
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.services import geo
from app.services.http import UpstreamError, fetch_json

LOCAL_KM = 25
USGS = "https://earthquake.usgs.gov/fdsnws/event/1/"
QUAKE_NEAR_KM, QUAKE_STRONG_KM = 100, 150


@lru_cache(maxsize=8)
def _read(path: str, modified: float) -> pd.DataFrame:
    return pd.read_csv(path)


def _table(data_dir: Path, name: str) -> pd.DataFrame | None:
    path = Path(data_dir) / "processed" / name
    return _read(str(path), path.stat().st_mtime) if path.exists() else None


def _within(table: pd.DataFrame, lat: float, lon: float, km: float) -> pd.DataFrame:
    lat2, lon2 = np.radians(table["latitude"]), np.radians(table["longitude"])
    a = (np.sin((lat2 - np.radians(lat)) / 2) ** 2
         + np.cos(np.radians(lat)) * np.cos(lat2) * np.sin((lon2 - np.radians(lon)) / 2) ** 2)
    return table[6371 * 2 * np.arcsin(np.sqrt(a)) <= km]


def local_records(data_dir: Path, lat: float, lon: float) -> dict[str, list[str]]:
    """Plain-language facts about past events near a point, keyed by hazard."""
    facts = {}
    if not geo.in_nepal(lat, lon):  # these catalogues cover Nepal only: "0 events" would be false
        return facts
    slides = _table(data_dir, "nepal_landslides.csv")
    if slides is not None:
        near = _within(slides, lat, lon, LOCAL_KM)
        years = f"{slides['date'].min()[:4]}–{slides['date'].max()[:4]}"
        facts["landslide"] = [f"{len(near)} landslides catalogued within {LOCAL_KM} km ({years}, "
                              "NASA Global Landslide Catalog; reporting is incomplete)."]
    fires = _table(data_dir, "nepal_fire_cells.csv")
    if fires is not None:
        count = int(_within(fires, lat, lon, LOCAL_KM)["detections"].sum())
        facts["wildfire"] = [f"{count} satellite fire detections within {LOCAL_KM} km "
                             "(NASA MODIS, 2015–2024)."]
    return facts


def seismic_level(near_events: int, strongest: float) -> str:
    """Level from the recorded seismic history around a point."""
    if strongest >= 7:
        return "Critical"
    if strongest >= 6 or near_events >= 40:
        return "High"
    return "Moderate" if near_events >= 10 else "Low"


def earthquake_assessment(data_dir: Path, lat: float, lon: float) -> dict:
    """Long-term seismic exposure. Earthquakes cannot be predicted and are not."""
    result = {
        "hazard": "earthquake", "label": "Earthquake (seismic history)", "method": "history",
        "score": None, "level": "Unknown", "target_date": None, "daily": [], "factors": [],
        "missing_inputs": [], "model": None, "data_completeness": 0.0, "history": [],
        "notes": ["Earthquakes cannot be predicted. This level describes past seismicity only and "
                  "does not change from day to day."],
    }
    seismicity = _nepal_quakes(data_dir, lat, lon) if geo.in_nepal(lat, lon) else _usgs_quakes(lat, lon)
    if seismicity is None:
        result["missing_inputs"] = ["Earthquake catalogue"]
        result["notes"].append("Earthquake records are unavailable right now.")
        return result

    count, strongest, strongest_date, since = seismicity
    level = seismic_level(count, strongest)
    facts = [f"{count} earthquakes of magnitude 4+ within {QUAKE_NEAR_KM} km since {since} (USGS)."]
    if strongest_date:
        facts.append(f"Strongest within {QUAKE_STRONG_KM} km: M{strongest:.1f} on {strongest_date}.")
    result["notes"].append(f"How the level is set: Critical if a magnitude 7+ struck within {QUAKE_STRONG_KM} km "
                           f"since {since}; High for 6+, or 40 quakes within {QUAKE_NEAR_KM} km; Moderate for "
                           "10 quakes; otherwise Low.")
    result.update(level=level, data_completeness=1.0, history=facts,
                  risk_fraction={"Low": 0.1, "Moderate": 0.375, "High": 0.625, "Critical": 0.875}[level])
    return result


def _nepal_quakes(data_dir: Path, lat: float, lon: float) -> tuple | None:
    """(count nearby, strongest magnitude, its date, first year) from the shipped catalogue."""
    table = _table(data_dir, "nepal_earthquakes.csv")
    if table is None:
        return None
    strong = _within(table, lat, lon, QUAKE_STRONG_KM)
    worst = strong.loc[strong["mag"].idxmax()] if len(strong) else None
    return (len(_within(table, lat, lon, QUAKE_NEAR_KM)), 0.0 if worst is None else float(worst["mag"]),
            None if worst is None else worst["date"], table["date"].min()[:4])


def _usgs_quakes(lat: float, lon: float) -> tuple | None:
    """The same four facts for anywhere else, asked from USGS."""
    base = {"format": "geojson", "latitude": lat, "longitude": lon, "minmagnitude": 4,
            "starttime": "1950-01-01"}
    try:
        count, _ = fetch_json(USGS + "count", {**base, "maxradiuskm": QUAKE_NEAR_KM}, ttl=86400 * 30)
        top, _ = fetch_json(USGS + "query", {**base, "maxradiuskm": QUAKE_STRONG_KM,
                                             "orderby": "magnitude", "limit": 1}, ttl=86400 * 30)
        if not top["features"]:
            return count["count"], 0.0, None, "1950"
        props = top["features"][0]["properties"]
        when = datetime.fromtimestamp(props["time"] / 1000, timezone.utc).date().isoformat()
        return count["count"], float(props["mag"]), when, "1950"
    except (UpstreamError, KeyError, TypeError):
        return None
