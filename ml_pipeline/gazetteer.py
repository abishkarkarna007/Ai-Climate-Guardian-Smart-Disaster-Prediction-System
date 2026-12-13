"""Build the offline Nepal gazetteer and map boundaries in app/data/.

    python -m ml_pipeline.gazetteer

Sources:
    GeoNames NP dump (CC BY 4.0): provinces, districts, municipalities, towns
    geoBoundaries NPL ADM0 / ADM1 (CC BY 4.0 / CC BY 3.0 IGO): outlines
    Open-Meteo elevation API: height of every place
"""
import csv
import io
import json
import re
import time
import zipfile
from pathlib import Path

import requests

from ml_pipeline.sites import MONITORED

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "data"
RAW = ROOT / "datasets" / "raw"

GEONAMES_URL = "https://download.geonames.org/export/dump/NP.zip"
BOUNDARY_API = "https://www.geoboundaries.org/api/current/gbOpen/NPL/{level}/"
ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"

PROVINCES = {"1": "Koshi", "2": "Madhesh", "3": "Bagmati", "4": "Gandaki", "5": "Lumbini",
             "6": "Karnali", "7": "Sudurpashchim"}
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

session = requests.Session()
session.headers["User-Agent"] = "climate-research-client/1.0"


def download(url: str, name: str) -> bytes:
    path = RAW / name
    if not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        response = session.get(url, timeout=180)
        response.raise_for_status()
        path.write_bytes(response.content)
    return path.read_bytes()


def geonames_rows() -> list[list[str]]:
    archive = zipfile.ZipFile(io.BytesIO(download(GEONAMES_URL, "geonames_NP.zip")))
    text = archive.read("NP.txt").decode("utf-8")
    return list(csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE))


def build_places(rows: list[list[str]]) -> list[dict]:
    districts = {r[11]: r[1] for r in rows if r[7] == "ADM2" and r[10] in PROVINCES}
    places, seen = [], set()

    def add(name, kind, lat, lon, admin1, admin2, population, alternates):
        aliases = sorted({a for a in alternates.split(",") if DEVANAGARI.search(a)})[:4]
        key = (name.lower(), kind, admin2)
        if key in seen:
            return
        seen.add(key)
        places.append({"name": name, "type": kind, "district": districts.get(admin2, ""),
                       "province": PROVINCES.get(admin1, ""), "latitude": round(float(lat), 4),
                       "longitude": round(float(lon), 4), "population": int(population or 0),
                       "aliases": aliases})

    for site in MONITORED:
        # Admin names come from the closest populated place.
        near = min((r for r in rows if r[6] == "P" and r[10] in PROVINCES and r[11] in districts),
                   key=lambda r: (float(r[4]) - site["lat"]) ** 2 + (float(r[5]) - site["lon"]) ** 2)
        add(site["name"], "city", site["lat"], site["lon"], near[10], near[11], near[14], near[3])
        places[-1]["monitored"] = True
    for r in rows:
        name, alternates, lat, lon, cls, code, admin1, admin2 = r[1], r[3], r[4], r[5], r[6], r[7], r[10], r[11]
        if admin1 not in PROVINCES:
            continue
        if code == "ADM1":
            add(PROVINCES[admin1], "province", lat, lon, admin1, "", r[14], alternates)
        elif code == "ADM2":
            add(name, "district", lat, lon, admin1, admin2, r[14], alternates)
        elif code == "ADM3":
            add(name, "municipality", lat, lon, admin1, admin2, r[14], alternates)
        elif cls == "P" and (code.startswith("PPLA") or code == "PPLC" or int(r[14] or 0) >= 5000):
            add(name, "town", lat, lon, admin1, admin2, r[14], alternates)
    return places


def without_duplicate_towns(places: list[dict]) -> list[dict]:
    """A monitored city and the GeoNames town of the same name are one place."""
    cities = {p["name"].lower() for p in places if p["type"] == "city"}
    return [p for p in places if not (p["type"] == "town" and p["name"].lower() in cities)]


def add_elevations(places: list[dict]) -> None:
    for start in range(0, len(places), 100):
        batch = places[start:start + 100]
        for attempt in range(5):
            response = session.get(ELEVATION_URL, params={
                "latitude": ",".join(str(p["latitude"]) for p in batch),
                "longitude": ",".join(str(p["longitude"]) for p in batch)}, timeout=60)
            if response.status_code != 429:
                break
            time.sleep(65)
        response.raise_for_status()
        for place, height in zip(batch, response.json()["elevation"]):
            place["elevation"] = None if height is None else round(height)


def boundary(level: str) -> dict:
    info = json.loads(download(BOUNDARY_API.format(level=level), f"boundary_{level}.json"))
    data = json.loads(download(info["simplifiedGeometryGeoJSON"], f"boundary_{level}.geojson"))

    def rounded(value):
        if isinstance(value, list):
            return [rounded(v) for v in value]
        return round(value, 4)

    return {"type": "FeatureCollection", "source": f"geoBoundaries ({info['boundaryLicense']})",
            "features": [{"type": "Feature", "properties": {"name": f["properties"].get("shapeName")},
                          "geometry": {"type": f["geometry"]["type"],
                                       "coordinates": rounded(f["geometry"]["coordinates"])}}
                         for f in data["features"]]}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    places = without_duplicate_towns(build_places(geonames_rows()))
    add_elevations(places)
    (OUT / "gazetteer.json").write_text(json.dumps(places, ensure_ascii=False, separators=(",", ":")),
                                        encoding="utf-8")
    for level, name in (("ADM0", "nepal.geojson"), ("ADM1", "provinces.geojson")):
        (OUT / name).write_text(json.dumps(boundary(level), separators=(",", ":")), encoding="utf-8")
    counts = {}
    for place in places:
        counts[place["type"]] = counts.get(place["type"], 0) + 1
    print("Places:", counts)


if __name__ == "__main__":
    main()
