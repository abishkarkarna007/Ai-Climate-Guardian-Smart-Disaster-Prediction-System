"""Observed conditions, forecasts and location search."""
from flask import Blueprint, request
from flask_login import login_required

from app.services import geo, weather
from app.utils.responses import ok
from app.utils.validation import any_coordinates, clean_text, coordinates

bp = Blueprint("weather", __name__, url_prefix="/api")


@bp.get("/weather/current")
@login_required
def current():
    return ok(weather.current_weather(*coordinates(request.args)))


@bp.get("/weather/forecast")
@login_required
def forecast():
    return ok(weather.forecast(*coordinates(request.args)))


@bp.get("/locations/search")
@login_required
def search():
    """Offline search of Nepalese places only."""
    query = clean_text(request.args.get("q"), "Search", 80)
    return ok(geo.search(query) if len(query) >= 2 else [])


@bp.get("/locations/resolve")
@login_required
def resolve():
    """Tell whether a point is inside Nepal and, if so, name the nearest place."""
    lat, lon = any_coordinates(request.args)
    if not geo.in_nepal(lat, lon):
        return ok({"inside_nepal": False, "message": geo.OUTSIDE_MESSAGE,
                   "default": geo.default_location()})
    place, away = geo.nearest(lat, lon)
    return ok({"inside_nepal": True, "nearest": place, "distance_km": round(away, 1)})


@bp.get("/locations/boundaries")
@login_required
def boundaries():
    return ok(geo.boundaries())
