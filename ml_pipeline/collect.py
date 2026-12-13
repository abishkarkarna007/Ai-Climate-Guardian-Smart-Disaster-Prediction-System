"""Step 1 - dataset collection.

Downloads public datasets and writes labelled tables to datasets/processed/.
Raw responses are cached in datasets/raw/ so an interrupted run resumes without
downloading anything twice.

    python -m ml_pipeline.collect

Sources (no API key needed):
    Open-Meteo archive (ERA5 reanalysis) and flood API (GloFAS)
    NASA Global Landslide Catalog
    NASA EONET wildfire events
    NOAA IBTrACS tropical cyclone best tracks
    US Drought Monitor county statistics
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
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"
IBTRACS_URL = ("https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-"
               "stewardship-ibtracs/v04r01/access/csv/ibtracs.{basin}.list.v04r01.csv")
USDM_URL = ("https://usdmdataservices.unl.edu/api/CountyStatistics/"
            "GetDroughtSeverityStatisticsByAreaPercent")

START, END = "2016-01-01", "2024-12-31"
NORMALS_UNTIL = "2021-12-31"  # climatology uses the training period only
EVENTS_PER_HAZARD = 220
NEGATIVES_PER_EVENT = 2
SEED = 42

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


def collect_drought() -> None:
    rows = []
    for site in (s for s in SITES if s.get("fips")):
        log.info("Drought labels %s", site["name"])
        text = fetch(USDM_URL, {"aoi": site["fips"], "startdate": "1/1/2016",
                                "enddate": "12/31/2024", "statisticsType": "1"}, pause=1)
        table = pd.read_csv(pd.io.common.StringIO(text))
        for _, row in table.iterrows():
            rows.append({"site": site["key"],
                         "date": datetime.strptime(str(int(row["MapDate"])), "%Y%m%d").date(),
                         "d2_area": float(row["D2"]) + float(row["D3"]) + float(row["D4"])
                         if "D2" in row else 0.0})
    table = pd.DataFrame(rows)
    # statisticsType=1 reports exclusive categories, so D2+D3+D4 is the D2-or-worse area.
    table.to_csv(PROCESSED / "drought_labels.csv", index=False)


def collect_storms() -> None:
    """Days on which a tropical storm (>= 34 kt) was within 250 km of a coastal site."""
    tracks = []
    for basin in ("NI", "WP", "NA"):
        log.info("IBTrACS %s", basin)
        text = fetch(IBTRACS_URL.format(basin=basin), name=f"ibtracs_{basin}.csv")
        table = pd.read_csv(pd.io.common.StringIO(text), skiprows=[1], low_memory=False,
                            usecols=["SID", "NAME", "ISO_TIME", "LAT", "LON", "WMO_WIND", "USA_WIND"],
                            keep_default_na=False)
        table = table[table["ISO_TIME"].str[:4].between("2016", "2024")]
        tracks.append(table)
    table = pd.concat(tracks)
    for column in ("LAT", "LON", "WMO_WIND", "USA_WIND"):
        table[column] = pd.to_numeric(table[column], errors="coerce")
    table = table[table[["WMO_WIND", "USA_WIND"]].max(axis=1) >= 34]
    table["date"] = table["ISO_TIME"].str[:10]
    rows = []
    for site in (s for s in SITES if s.get("coastal")):
        near = table[haversine(site["lat"], site["lon"], table["LAT"], table["LON"]) <= 250]
        for day, name in near.groupby("date")["NAME"].first().items():
            rows.append({"site": site["key"], "date": day, "storm": name})
    pd.DataFrame(rows).to_csv(PROCESSED / "storm_days.csv", index=False)


def haversine(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def landslide_events() -> pd.DataFrame:
    text = fetch(GLC_URL, name="nasa_global_landslide_catalog.csv")
    table = pd.read_csv(pd.io.common.StringIO(text), low_memory=False)
    table["date"] = pd.to_datetime(table["event_date"], format="%m/%d/%Y %I:%M:%S %p", errors="coerce")
    rain = ["rain", "downpour", "continuous_rain", "monsoon", "tropical_cyclone"]
    table = table[table["landslide_trigger"].isin(rain)
                  & table["location_accuracy"].isin(["exact", "1km", "5km"])
                  & table["date"].between("2008-01-01", "2016-12-31")]
    return table[["date", "latitude", "longitude"]].dropna()


def wildfire_events() -> pd.DataFrame:
    rows = []
    for year in range(2018, 2025):
        text = fetch(EONET_URL, {"category": "wildfires", "status": "all",
                                 "start": f"{year}-01-01", "end": f"{year}-12-31", "limit": 600}, pause=2)
        for event in json.loads(text).get("events", []):
            geometry = event.get("geometry") or []
            if geometry and geometry[0].get("type") == "Point":
                lon, lat = geometry[0]["coordinates"][:2]
                rows.append({"date": pd.Timestamp(geometry[0]["date"][:10]),
                             "latitude": lat, "longitude": lon})
    return pd.DataFrame(rows)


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
    collect_storms()
    collect_drought()
    case_crossover(landslide_events(), "landslide", 2008, 2016)
    case_crossover(wildfire_events(), "wildfire", 2018, 2024)
    collect_sites()
    log.info("Collection complete")


if __name__ == "__main__":
    main()
