"""Impact zone, direction of movement and a way out, for planning only.

Nothing here is measured for a live disaster. Zones are indicative distances,
direction is the current wind, and the route comes from OpenStreetMap roads
without knowing about damage or closures. Every result says so.
"""
import math

from app.services import geo, hazards, weather
from app.services.http import UpstreamError, fetch_json

ROUTE_URL = "https://router.project-osrm.org/route/v1/driving/"
SEARCH_KM = 40
# Indicative planning radius (km) around the selected place.
RADIUS_KM = {"flood": 5, "landslide": 2, "wildfire": 5, "cyclone": 25}
# Hazards where travelling is the wrong advice.
STAY = {
    "cyclone": "Shelter inside a strong building, away from windows. Do not travel during the storm.",
    "heatwave": "Heat covers a whole region: stay in the coolest place you can, drink water and check on others.",
    "drought": "Drought develops over months across a region. There is nothing to flee from.",
    "earthquake": "Earthquakes do not travel like storms and cannot be predicted. Drop, cover and hold on, "
                  "then move to open ground away from buildings.",
}
POINTS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2, turn = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    x = math.sin(turn) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(turn)
    return math.degrees(math.atan2(x, y)) % 360


def compass(degrees: float) -> str:
    return POINTS[round(degrees / 45) % 8]


def offset(lat: float, lon: float, degrees: float, km: float) -> tuple[float, float]:
    """The point ``km`` away in the given direction (short distances)."""
    angle = math.radians(degrees)
    return (lat + km * math.cos(angle) / 111.32,
            lon + km * math.sin(angle) / (111.32 * max(0.05, math.cos(math.radians(lat)))))


def _movement(lat: float, lon: float, hazard: str) -> dict | None:
    """Fire, smoke and storms are pushed by the wind; nothing else has a direction."""
    if hazard not in ("wildfire", "cyclone"):
        return None
    try:
        now = weather.current_weather(lat, lon)
    except UpstreamError:
        return None
    wind_from = now.get("wind_direction")
    if wind_from is None:
        return None
    towards = (wind_from + 180) % 360
    return {"towards": round(towards), "compass": compass(towards), "wind_kmh": now["wind_speed"],
            "source": now["source"]}


def _destination(lat: float, lon: float, hazard: str, radius: float, movement: dict | None) -> dict | None:
    """The nearest Nepalese town outside the zone that suits this hazard."""
    if not geo.in_nepal(lat, lon):
        return None
    here = geo.nearest(lat, lon)[0].get("elevation")
    best = None
    for place in geo.places():
        if place["type"] not in ("city", "municipality", "town"):
            continue
        away = geo.distance_km(lat, lon, place["latitude"], place["longitude"])
        if not radius + 1 <= away <= radius + SEARCH_KM or (best and away >= best[0]):
            continue
        height = place.get("elevation")
        if hazard == "flood" and (here is None or height is None or height < here + 50):
            continue
        if movement:  # never towards where the wind is taking the fire
            difference = abs((bearing(lat, lon, place["latitude"], place["longitude"])
                              - movement["towards"] + 180) % 360 - 180)
            if difference < 90:
                continue
        best = (away, place)
    if not best:
        return None
    away, place = best
    reason = {"flood": f"higher ground, about {round((place.get('elevation') or 0) - (here or 0))} m above you",
              "wildfire": "not downwind of you", "landslide": "outside the zone"}[hazard]
    return {"name": place["name"], "latitude": place["latitude"], "longitude": place["longitude"],
            "straight_km": round(away, 1), "reason": reason}


def _route(lat: float, lon: float, target: dict) -> dict:
    try:
        data, _ = fetch_json(f"{ROUTE_URL}{lon},{lat};{target['longitude']},{target['latitude']}",
                             {"overview": "simplified", "geometries": "geojson"}, ttl=86400, timeout=12)
        best = data["routes"][0]
        return {"kind": "road", "path": best["geometry"]["coordinates"],
                "distance_km": round(best["distance"] / 1000, 1), "minutes": round(best["duration"] / 60)}
    except (UpstreamError, KeyError, IndexError):
        return {"kind": "straight", "path": [[lon, lat], [target["longitude"], target["latitude"]]],
                "distance_km": target["straight_km"], "minutes": None}


def _recent_quake(lat: float, lon: float) -> dict | None:
    try:
        events = hazards.earthquakes()["events"]
    except (UpstreamError, KeyError):
        return None
    near = [e for e in events if (e["magnitude"] or 0) >= 4
            and geo.distance_km(lat, lon, e["latitude"], e["longitude"]) <= 300]
    return max(near, key=lambda e: e["magnitude"], default=None)


def plan(lat: float, lon: float, hazard: str) -> dict:
    result = {"hazard": hazard, "centre": [lon, lat], "radius_km": RADIUS_KM.get(hazard), "radius_note": "",
              "movement": _movement(lat, lon, hazard), "destination": None, "route": None, "advice": "",
              "warning": "Planning estimate only. Follow police, local authorities and official warnings; "
                         "roads may be blocked or unsafe."}
    if result["radius_km"]:
        result["radius_note"] = "Indicative planning distance, not a measured footprint of a real event."

    if hazard == "earthquake":
        quake = _recent_quake(lat, lon)
        if quake:
            result.update(centre=[quake["longitude"], quake["latitude"]],
                          radius_km=round(10 ** (0.5 * quake["magnitude"] - 1.8)),
                          radius_note=f"Rough strong-shaking radius for the M{quake['magnitude']:.1f} recorded "
                                      f"{quake['time'][:10]} ({quake['place']}). Depth and ground change it greatly.")
        else:
            result["radius_note"] = "No magnitude 4+ earthquake within 300 km in the past week, so there is no zone."

    if hazard in STAY:
        result["advice"] = STAY[hazard]
        return result

    result["destination"] = _destination(lat, lon, hazard, result["radius_km"], result["movement"])
    if result["destination"]:
        result["route"] = _route(lat, lon, result["destination"])
    elif geo.in_nepal(lat, lon):
        result["advice"] = ("No suitable town within range. Move to higher ground on foot."
                            if hazard == "flood" else "No suitable town within range. Move away from the hazard.")
    else:
        result["advice"] = "Town suggestions and routes are available for places in Nepal only."
    return result
