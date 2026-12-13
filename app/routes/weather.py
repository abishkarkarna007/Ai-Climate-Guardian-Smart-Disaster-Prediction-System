"""Observed conditions, forecasts and location search."""
from flask import Blueprint, request
from flask_login import login_required

from app.services import geo, weather
from app.utils.responses import ok
from app.utils.validation import clean_text, coordinates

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
    """Places in Nepal (offline gazetteer) and in other countries."""
    query = clean_text(request.args.get("q"), "Search", 80)
    return ok(geo.search_all(query) if len(query) >= 2 else [])


@bp.get("/locations/resolve")
@login_required
def resolve():
    """Name a point: the nearest town in Nepal, otherwise its coordinates."""
    lat, lon = coordinates(request.args)
    if geo.in_nepal(lat, lon):
        place, away = geo.nearest(lat, lon)
        return ok({"inside_nepal": True, "nearest": place, "distance_km": round(away, 1)})
    place = {"name": geo.describe(lat, lon), "country": "", "latitude": lat, "longitude": lon}
    return ok({"inside_nepal": False, "nearest": place, "distance_km": 0})


@bp.get("/locations/boundaries")
@login_required
def boundaries():
    return ok(geo.boundaries())
