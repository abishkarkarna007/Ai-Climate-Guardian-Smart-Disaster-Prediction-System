"""Location records and city search."""
from app.extensions import db
from app.models import Location
from app.services.http import fetch_json
from ml_pipeline.sites import MONITORED_KEYS, SITES

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


def seed_monitored_locations() -> None:
    if Location.query.filter_by(monitored=True).first():
        return
    by_key = {site["key"]: site for site in SITES}
    for key in MONITORED_KEYS:
        site = by_key[key]
        location = get_or_create(site["lat"], site["lon"], site["name"], site["country"])
        location.monitored = True
    db.session.commit()


def get_or_create(latitude: float, longitude: float, name: str, country: str = "") -> Location:
    latitude, longitude = round(latitude, 4), round(longitude, 4)
    location = Location.query.filter_by(latitude=latitude, longitude=longitude).first()
    if location is None:
        location = Location(name=name, country=country, latitude=latitude, longitude=longitude)
        db.session.add(location)
        db.session.commit()
    return location


def search(query: str) -> list[dict]:
    """Find cities and districts by name (Open-Meteo geocoding)."""
    payload, _ = fetch_json(GEOCODE_URL, {"name": query, "count": 8, "language": "en"}, ttl=86400)
    return [{"name": item["name"], "region": item.get("admin1", ""),
             "country": item.get("country", ""), "latitude": item["latitude"],
             "longitude": item["longitude"]} for item in payload.get("results", [])]
