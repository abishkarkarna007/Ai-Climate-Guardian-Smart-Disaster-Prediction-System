"""Location records."""
from app.extensions import db
from app.models import Location
from app.services import geo
from ml_pipeline.sites import MONITORED, WORLD


def seed_monitored_locations() -> None:
    """Make the monitored list match the configured sites."""
    sites = MONITORED + WORLD
    wanted = {(round(s["lat"], 4), round(s["lon"], 4)) for s in sites}
    changed = False
    for location in Location.query.filter(Location.monitored.is_(True)):
        if (location.latitude, location.longitude) not in wanted:
            location.monitored, changed = False, True
    for site in sites:
        location = get_or_create(site["lat"], site["lon"], site["name"], site["country"])
        if not location.monitored:
            location.monitored, changed = True, True
    if changed:
        db.session.commit()


def tracked(*criteria) -> list[Location]:
    """Locations matching the given filters, by name."""
    return Location.query.filter(*criteria).order_by(Location.name).all()


def monitored() -> list[Location]:
    return tracked(Location.monitored.is_(True))


def country_for(latitude: float, longitude: float) -> str:
    """Known only for Nepal; elsewhere the caller supplies it, if it can."""
    return "Nepal" if geo.in_nepal(latitude, longitude) else ""


def get_or_create(latitude: float, longitude: float, name: str, country: str | None = None) -> Location:
    latitude, longitude = round(latitude, 4), round(longitude, 4)
    location = Location.query.filter_by(latitude=latitude, longitude=longitude).first()
    if location is None:
        location = Location(name=name, latitude=latitude, longitude=longitude,
                            country=country_for(latitude, longitude) if country is None else country)
        db.session.add(location)
        db.session.commit()
    return location
