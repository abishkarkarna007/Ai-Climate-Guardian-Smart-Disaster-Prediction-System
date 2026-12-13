"""Historical disaster records for Nepal: statistics of the past, never predictions."""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

LOCAL_KM = 25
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
    table = _table(data_dir, "nepal_earthquakes.csv")
    if table is None:
        result["missing_inputs"] = ["Earthquake catalogue"]
        result["notes"].append("Data unavailable: run python -m ml_pipeline.collect.")
        return result

    near = _within(table, lat, lon, QUAKE_NEAR_KM)
    strong = _within(table, lat, lon, QUAKE_STRONG_KM)
    strongest = float(strong["mag"].max()) if len(strong) else 0.0
    level = seismic_level(len(near), strongest)
    since = table["date"].min()[:4]
    facts = [f"{len(near)} earthquakes of magnitude 4+ within {QUAKE_NEAR_KM} km since {since} (USGS)."]
    if len(strong):
        worst = strong.loc[strong["mag"].idxmax()]
        facts.append(f"Strongest within {QUAKE_STRONG_KM} km: M{worst['mag']:.1f} on {worst['date']}.")
    result.update(level=level, data_completeness=1.0, history=facts,
                  risk_fraction={"Low": 0.1, "Moderate": 0.375, "High": 0.625, "Critical": 0.875}[level])
    return result
