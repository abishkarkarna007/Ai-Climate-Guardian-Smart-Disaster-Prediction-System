"""Step 1 - dataset collection.

Downloads public datasets and writes labelled tables to datasets/processed/.
Raw responses are cached in datasets/raw/ so an interrupted run resumes without
downloading anything twice.

    python -m ml_pipeline.collect

Everything is restricted to Nepal. Sources (no API key needed):
    Open-Meteo archive (ERA5 reanalysis) and flood API (GloFAS)
    NASA Global Landslide Catalog (events in Nepal)
    NASA FIRMS MODIS yearly country files (active-fire detections in Nepal)
    USGS earthquake catalogue (Nepal and its immediate border region)
"""
import hashlib
import json
import logging
import random
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from app.ai_engine.features import DAILY_VARIABLES, compute_normals, daily_frame
from ml_pipeline.sites import SITES

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "datasets" / "raw"
PROCESSED = ROOT / "datasets" / "processed"

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FLOOD_URL = "https://flood-api.open-meteo.com/v1/flood"
GLC_URL = ("https://data.nasa.gov/docs/legacy/Global_Landslide_Catalog_Export/"
           "Global_Landslide_Catalog_Export_rows.csv")
MODIS_URL = "https://firms.modaps.eosdis.nasa.gov/data/country/modis/{year}/modis_{year}_Nepal.csv"
USGS_QUERY = "https://earthquake.usgs.gov/fdsnws/event/1/query"

START, END = "2016-01-01", "2024-12-31"
NORMALS_UNTIL = "2021-12-31"  # climatology uses the training period only
EVENTS_PER_HAZARD = 220
NEGATIVES_PER_EVENT = 2
SEED = 42
FIRE_YEARS = (2015, 2024)

log = logging.getLogger("collect")
session = requests.Session()
session.headers["User-Agent"] = "climate-research-client/1.0"


def fetch(url: str, params: dict | None = None, pause: float = 0.0, name: str | None = None) -> str:
    """GET with an on-disk cache and patient handling of rate limits."""
    RAW.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(json.dumps([url, params], sort_keys=True).encode()).hexdigest()[:16]
    path = RAW / (name or f"{digest}.txt")
    if path.exists():
        return path.read_text(encoding="utf-8")
    for attempt in range(80):
        try:
            response = session.get(url, params=params, timeout=300)
        except requests.RequestException as exc:
            log.warning("Network error (%s), retrying", exc.__class__.__name__)
            time.sleep(20)
            continue
        if response.status_code == 200:
            path.write_text(response.text, encoding="utf-8")
            time.sleep(pause)
            return response.text
        if response.status_code == 429:
            reason = response.text[:160]
            if "Daily" in reason:
                raise RuntimeError(f"Daily API quota exhausted; re-run tomorrow. {reason}")
            wait = 300 if "Hourly" in reason else 65
            log.warning("Rate limited (%s); waiting %ss", reason, wait)
            time.sleep(wait)
            continue
        if response.status_code >= 500:
            time.sleep(15)
            continue
        raise RuntimeError(f"{url} returned {response.status_code}: {response.text[:300]}")
    raise RuntimeError(f"Gave up on {url}")


def weather(lat: float, lon: float, start: str, end: str, pause: float) -> pd.DataFrame:
    text = fetch(ARCHIVE_URL, {
        "latitude": round(lat, 3), "longitude": round(lon, 3), "start_date": start,
        "end_date": end, "daily": ",".join(DAILY_VARIABLES), "timezone": "auto",
    }, pause)
    return daily_frame(json.loads(text)["daily"])


def river_point(lat: float, lon: float) -> tuple[float, float]:
    """Pick the neighbouring GloFAS cell with the most water (the river itself)."""
    offsets = (-0.1, -0.05, 0.0, 0.05, 0.1)
    points = [(round(lat + a, 3), round(lon + b, 3)) for a in offsets for b in offsets]
    text = fetch(FLOOD_URL, {
        "latitude": ",".join(str(p[0]) for p in points),
        "longitude": ",".join(str(p[1]) for p in points),
        "daily": "river_discharge", "start_date": "2020-01-01", "end_date": "2020-12-31",
    }, pause=2)
    means = []
    for item in json.loads(text):
        values = [v for v in item["daily"]["river_discharge"] if v is not None]
        means.append(np.mean(values) if values else 0.0)
    return points[int(np.argmax(means))]


def discharge(lat: float, lon: float) -> pd.DataFrame:
    point = river_point(lat, lon)
    text = fetch(FLOOD_URL, {"latitude": point[0], "longitude": point[1], "daily": "river_discharge",
                             "start_date": START, "end_date": END}, pause=2)
    daily = json.loads(text)["daily"]
    return pd.DataFrame({"date": pd.to_datetime(daily["time"]),
                         "discharge": daily["river_discharge"]})


def collect_sites() -> None:
    """Daily weather (and river discharge) for every reference site."""
    frames, normals = [], {}
    for index, site in enumerate(SITES, 1):
        log.info("Site %d/%d %s", index, len(SITES), site["name"])
        frame = weather(site["lat"], site["lon"], START, END, pause=17)
        if site.get("river"):
            frame = frame.merge(discharge(site["lat"], site["lon"]), on="date", how="left")
        else:
            frame["discharge"] = np.nan
        normals[site["key"]] = compute_normals(frame[frame["date"] <= NORMALS_UNTIL])
        frames.append(frame.assign(site=site["key"]))
    pd.concat(frames).to_csv(PROCESSED / "site_daily.csv.gz", index=False)
    (PROCESSED / "normals.json").write_text(json.dumps(normals), encoding="utf-8")


def landslide_catalog() -> pd.DataFrame:
    """Every catalogued landslide in Nepal, also shipped for local history."""
    text = fetch(GLC_URL, name="nasa_global_landslide_catalog.csv")
    table = pd.read_csv(pd.io.common.StringIO(text), low_memory=False)
    table = table[table["country_code"] == "NP"].copy()
    table["date"] = pd.to_datetime(table["event_date"], format="%m/%d/%Y %I:%M:%S %p", errors="coerce")
    table = table.dropna(subset=["date", "latitude", "longitude"])
    columns = ["date", "latitude", "longitude", "landslide_trigger", "location_accuracy", "fatality_count"]
    table[columns].sort_values("date").to_csv(PROCESSED / "nepal_landslides.csv", index=False,
                                              date_format="%Y-%m-%d")
    return table[columns]


def landslide_events(catalog: pd.DataFrame) -> pd.DataFrame:
    """Rain-triggered events located to within 5 km."""
    rain = ["rain", "downpour", "continuous_rain", "monsoon", "tropical_cyclone"]
    return catalog[catalog["landslide_trigger"].isin(rain)
                   & catalog["location_accuracy"].isin(["exact", "1km", "5km"])]


def fire_detections() -> pd.DataFrame:
    """MODIS vegetation-fire detections; also shipped as counts per 0.05 degree cell."""
    frames = []
    for year in range(FIRE_YEARS[0], FIRE_YEARS[1] + 1):
        text = fetch(MODIS_URL.format(year=year), name=f"modis_{year}_Nepal.csv", pause=1)
        frames.append(pd.read_csv(pd.io.common.StringIO(text), parse_dates=["acq_date"]))
    table = pd.concat(frames)
    table = table[(table["type"] == 0) & (table["confidence"] >= 50)]
    cells = table.assign(latitude=(table["latitude"] * 20).round() / 20,
                         longitude=(table["longitude"] * 20).round() / 20)
    cells = cells.groupby(["latitude", "longitude"]).size().reset_index(name="detections")
    cells.round(3).to_csv(PROCESSED / "nepal_fire_cells.csv", index=False)
    return table


def wildfire_events(detections: pd.DataFrame) -> pd.DataFrame:
    """Days with at least three confident detections within roughly 10 km."""
    strong = detections[(detections["confidence"] >= 70) & (detections["acq_date"].dt.year >= 2017)]
    cells = strong.assign(cell_lat=strong["latitude"].round(1), cell_lon=strong["longitude"].round(1))
    grouped = cells.groupby(["acq_date", "cell_lat", "cell_lon"]).agg(
        latitude=("latitude", "mean"), longitude=("longitude", "mean"), count=("frp", "size")).reset_index()
    return grouped[grouped["count"] >= 3].rename(columns={"acq_date": "date"})[
        ["date", "latitude", "longitude"]]


def collect_earthquakes() -> None:
    """USGS M4+ since 1950. The box includes the border region that shakes Nepal."""
    text = fetch(USGS_QUERY, {"format": "csv", "starttime": "1950-01-01", "endtime": str(date.today()),
                              "minmagnitude": 4, "minlatitude": 25.8, "maxlatitude": 31.0,
                              "minlongitude": 79.5, "maxlongitude": 88.8, "orderby": "time-asc"})
    table = pd.read_csv(pd.io.common.StringIO(text))
    table = table[table["type"] == "earthquake"]
    table["date"] = table["time"].str[:10]
    table[["date", "latitude", "longitude", "depth", "mag"]].to_csv(
        PROCESSED / "nepal_earthquakes.csv", index=False)


def case_crossover(events: pd.DataFrame, hazard: str, first_year: int, last_year: int) -> None:
    """Positive = weather before a real event; negatives = same place, other dates."""
    rng = random.Random(SEED)
    events = events.drop_duplicates(subset=["date"]).sample(
        n=min(EVENTS_PER_HAZARD, events["date"].nunique()), random_state=SEED)
    rows = []
    span = (date(last_year, 12, 31) - date(first_year, 2, 1)).days
    for index, event in enumerate(events.itertuples(), 1):
        if index % 25 == 0:
            log.info("%s events %d/%d", hazard, index, len(events))
        event_day = event.date.date()
        samples = [(event_day, 1)]
        while len(samples) < 1 + NEGATIVES_PER_EVENT:
            candidate = date(first_year, 2, 1) + timedelta(days=rng.randrange(span))
            if abs((candidate - event_day).days) > 30:
                samples.append((candidate, 0))
        for day, label in samples:
            frame = weather(event.latitude, event.longitude,
                            str(day - timedelta(days=30)), str(day), pause=0.2)
            rows.append(frame.assign(sample=f"{hazard}-{index}-{day}", group=index, label=label,
                                     latitude=event.latitude, longitude=event.longitude))
    pd.concat(rows).to_csv(PROCESSED / f"{hazard}_windows.csv.gz", index=False)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    collect_earthquakes()
    catalog = landslide_catalog()
    detections = fire_detections()
    case_crossover(landslide_events(catalog), "landslide", 2007, 2016)
    case_crossover(wildfire_events(detections), "wildfire", 2017, 2024)
    collect_sites()
    log.info("Collection complete")


if __name__ == "__main__":
    main()
