"""Nepal geography: the geofence and the offline gazetteer.

Every coordinate the application accepts is checked here, so no part of it can
be pointed at a place outside Nepal. Data is built by ``ml_pipeline/gazetteer.py``.
"""
import difflib
import json
import math
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

OUTSIDE_MESSAGE = "Climate Guardian currently supports Nepal only. This location is outside Nepal."
# Order in which equally good name matches are listed.
TYPE_RANK = {"city": 0, "district": 1, "province": 2, "municipality": 3, "town": 4}


@lru_cache(maxsize=None)
def _file(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def boundaries() -> dict:
    return {"country": _file("nepal.geojson"), "provinces": _file("provinces.geojson")}


def places() -> list[dict]:
    return _file("gazetteer.json")


@lru_cache(maxsize=1)
def _rings() -> tuple:
    rings = []
    for feature in _file("nepal.geojson")["features"]:
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        rings += [tuple((p[0], p[1]) for p in ring) for polygon in polygons for ring in polygon]
    return tuple(rings)


@lru_cache(maxsize=4096)
def in_nepal(latitude: float, longitude: float) -> bool:
    """Ray casting against the national outline."""
    if not (26.0 <= latitude <= 30.6 and 79.9 <= longitude <= 88.3):
        return False
    inside = False
    for ring in _rings():
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > latitude) != (y2 > latitude) and \
                    longitude < (x2 - x1) * (latitude - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * math.asin(min(1.0, math.sqrt(a)))


def terrain_band(elevation: float | None) -> str:
    """Broad physiographic belt judged from the height of the place alone."""
    if elevation is None:
        return ""
    if elevation < 600:
        return "Terai and lowland valleys"
    return "Hill region" if elevation < 2500 else "Himalayan high mountains"


def public(place: dict) -> dict:
    return {"name": place["name"], "type": place["type"], "district": place["district"],
            "province": place["province"], "country": "Nepal", "latitude": place["latitude"],
            "longitude": place["longitude"], "elevation": place.get("elevation"),
            "terrain": terrain_band(place.get("elevation"))}


def default_location() -> dict:
    return public(next(p for p in places() if p["name"] == "Kathmandu" and p["type"] == "city"))


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9ऀ-ॿ]+", " ", text.lower()).strip()


def search(query: str, limit: int = 10) -> list[dict]:
    """Nepalese places matching ``query`` by name (English or Devanagari)."""
    wanted = _key(query)
    if not wanted:
        return []
    scored = []
    for place in places():
        best = None
        for name in (place["name"], *place["aliases"]):
            key = _key(name)
            if key == wanted:
                match = 0
            elif key.startswith(wanted):
                match = 1
            elif any(word.startswith(wanted) for word in key.split()):
                match = 2
            elif len(wanted) >= 3 and wanted in key:
                match = 3
            else:
                continue
            best = match if best is None else min(best, match)
        if best is not None:
            scored.append((best, TYPE_RANK[place["type"]], -place["population"], place["name"], place))
    if not scored and len(wanted) >= 4:  # tolerate spelling variants such as "Chitawan"
        names = {_key(p["name"]): p for p in reversed(places())}
        scored = [(4, 0, 0, n, names[n]) for n in difflib.get_close_matches(wanted, names, n=limit, cutoff=0.75)]
    scored.sort(key=lambda item: item[:4])
    return [public(item[4]) for item in scored[:limit]]


def nearest(latitude: float, longitude: float) -> tuple[dict, float]:
    """Closest supported city, municipality or town, and its distance in km."""
    candidates = (p for p in places() if p["type"] in ("city", "municipality", "town"))
    place = min(candidates, key=lambda p: distance_km(latitude, longitude, p["latitude"], p["longitude"]))
    return public(place), distance_km(latitude, longitude, place["latitude"], place["longitude"])


def describe(latitude: float, longitude: float) -> str:
    place, away = nearest(latitude, longitude)
    return place["name"] if away < 3 else f"Near {place['name']}"
