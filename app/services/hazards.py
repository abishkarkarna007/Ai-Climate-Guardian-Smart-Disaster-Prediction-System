"""Observed events and official alerts: USGS, GDACS, NASA FIRMS / EONET."""
import csv
import io
import logging
from datetime import datetime, timezone

from flask import current_app

from app.models import iso, utcnow
from app.services import geo
from app.services.http import UpstreamError, cache_get, cache_put, fetch_json, fetch_text

log = logging.getLogger(__name__)

USGS_FEED = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_week.geojson"
USGS_COUNT = "https://earthquake.usgs.gov/fdsnws/event/1/count"
GDACS_URL = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/EVENTS4APP"
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"
FIRMS_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/VIIRS_SNPP_NRT/world/1"

GDACS_TYPES = {"EQ": "earthquake", "TC": "cyclone", "FL": "flood", "DR": "drought",
               "WF": "wildfire", "VO": "volcano"}


distance_km = geo.distance_km
# Globe markers outside Nepal (each is clamped to the terrain, which is costly to draw).
MAP_MIN_MAGNITUDE, MAP_MAX_EVENTS = 4.5, 100


def for_map(name: str, layer: dict) -> dict:
    """Fewer markers so the globe stays responsive: everything in Nepal, the notable ones elsewhere.

    Alerting uses the full feeds; only the drawing is thinned.
    """
    if name == "official":  # minor (green) alerts are never drawn
        return dict(layer, events=[e for e in layer["events"] if e["level"] != "Green"])
    home, away = [], []
    for event in layer["events"]:
        (home if geo.in_nepal(event["latitude"], event["longitude"]) else away).append(event)
    if name == "earthquakes":
        away = [e for e in away if (e["magnitude"] or 0) >= MAP_MIN_MAGNITUDE]
    return dict(layer, events=home + away[:MAP_MAX_EVENTS])


def earthquakes() -> dict:
    """Magnitude 2.5+ earthquakes of the past week (observed, not predicted)."""
    data, meta = fetch_json(USGS_FEED, ttl=300)
    events = []
    for feature in data.get("features", []):
        lon, lat, depth = feature["geometry"]["coordinates"][:3]
        props = feature["properties"]
        when = datetime.fromtimestamp(props["time"] / 1000, timezone.utc)
        events.append({"latitude": lat, "longitude": lon, "magnitude": props["mag"], "depth_km": depth,
                       "place": props["place"], "time": when.isoformat(timespec="seconds"),
                       "url": props["url"]})
    return {"events": events, "source": "USGS", "data_kind": "observed", **meta}


def earthquake_count(lat: float, lon: float, year: int) -> int | None:
    try:
        data, _ = fetch_json(USGS_COUNT, {
            "format": "geojson", "latitude": lat, "longitude": lon, "maxradiuskm": 200,
            "minmagnitude": 4.5, "starttime": f"{year}-01-01", "endtime": f"{year + 1}-01-01",
        }, ttl=86400 * 7)
        return data["count"]
    except (UpstreamError, KeyError):
        return None


def official_alerts() -> dict:
    """Current GDACS (UN / European Commission) multi-hazard alerts."""
    data, meta = fetch_json(GDACS_URL, ttl=900, timeout=8)
    events = []
    for feature in data.get("features", []):
        props = feature["properties"]
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "Point" or props.get("iscurrent") != "true":
            continue
        lon, lat = geometry["coordinates"][:2]
        events.append({
            "id": f"{props['eventtype']}-{props['eventid']}",
            "hazard": GDACS_TYPES.get(props["eventtype"], props["eventtype"].lower()),
            "level": props.get("alertlevel", "Green"), "name": props.get("name", ""),
            "country": props.get("country", ""), "latitude": lat, "longitude": lon,
            "from": props.get("fromdate"), "to": props.get("todate"),
            "detail": (props.get("severitydata") or {}).get("severitytext", ""),
            "url": (props.get("url") or {}).get("report"),
        })
    return {"events": events, "source": "GDACS", "data_kind": "official alert", **meta}


def wildfires() -> dict:
    """NASA FIRMS satellite detections when a key is set, otherwise NASA EONET."""
    key = current_app.config["FIRMS_MAP_KEY"]
    if key:
        try:
            return _firms(key)
        except (UpstreamError, KeyError, ValueError):
            log.warning("FIRMS unavailable; falling back to EONET")
    data, meta = fetch_json(EONET_URL, {"category": "wildfires", "status": "open",
                                        "days": 60, "limit": 500}, ttl=1800, timeout=40)
    events = []
    for event in data.get("events", []):
        geometry = event.get("geometry") or []
        if geometry and geometry[-1].get("type") == "Point":
            lon, lat = geometry[-1]["coordinates"][:2]
            events.append({"latitude": lat, "longitude": lon, "name": event["title"],
                           "time": geometry[-1]["date"]})
    return {"events": events, "source": "NASA EONET (reported wildfire events)",
            "data_kind": "observed", "fallback": True, **meta}


def _firms(key: str) -> dict:
    cache_key = "firms:world"
    cached = cache_get(cache_key)
    if not cached or (utcnow() - cached.fetched_at).total_seconds() > 3600:
        rows = list(csv.DictReader(io.StringIO(fetch_text(FIRMS_URL.format(key=key), timeout=60))))
        if rows and "latitude" not in rows[0]:
            raise ValueError("unexpected FIRMS response")
        rows.sort(key=lambda r: float(r.get("frp") or 0), reverse=True)
        events = [{"latitude": float(r["latitude"]), "longitude": float(r["longitude"]),
                   "name": f"Fire detection, {r.get('frp', '?')} MW",
                   "time": f"{r['acq_date']} {r['acq_time']}"} for r in rows[:1500]]
        cache_put(cache_key, events)
        cached = cache_get(cache_key)
    return {"events": cached.payload, "source": "NASA FIRMS VIIRS (last 24 h)",
            "data_kind": "observed", "fallback": False, "stale": False,
            "fetched_at": iso(cached.fetched_at)}
