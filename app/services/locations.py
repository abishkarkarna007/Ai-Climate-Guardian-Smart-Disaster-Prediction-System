"""Location records. Only places inside Nepal are stored, scanned or shown."""
from app.extensions import db
from app.models import Alert, Location
from app.services import geo
from ml_pipeline.sites import MONITORED


def seed_monitored_locations() -> None:
    """Make the monitored list match MONITORED and retire anything outside Nepal.

    Rows from an earlier, international installation are kept in the database
    but are no longer scanned, listed or alerted on.
    """
    wanted = {(round(s["lat"], 4), round(s["lon"], 4)) for s in MONITORED}
    changed = False
    for location in Location.query.all():
        if location.monitored and (location.latitude, location.longitude) not in wanted:
            location.monitored, changed = False, True
        if not is_supported(location):
            for alert in Alert.query.filter_by(location_id=location.id, active=True):
                alert.active, changed = False, True
    for site in MONITORED:
        location = get_or_create(site["lat"], site["lon"], site["name"])
        if not location.monitored:
            location.monitored, changed = True, True
    if changed:
        db.session.commit()


def is_supported(location: Location) -> bool:
    return geo.in_nepal(location.latitude, location.longitude)


def tracked(*criteria) -> list[Location]:
    """Locations inside Nepal matching the given filters."""
    return [l for l in Location.query.filter(*criteria).order_by(Location.name) if is_supported(l)]


def monitored() -> list[Location]:
    return tracked(Location.monitored.is_(True))


def get_or_create(latitude: float, longitude: float, name: str) -> Location:
    latitude, longitude = round(latitude, 4), round(longitude, 4)
    location = Location.query.filter_by(latitude=latitude, longitude=longitude).first()
    if location is None:
        location = Location(name=name, country="Nepal", latitude=latitude, longitude=longitude)
        db.session.add(location)
        db.session.commit()
    return location
