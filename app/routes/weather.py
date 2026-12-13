"""Observed conditions, forecasts and location search."""
from flask import Blueprint, request
from flask_login import login_required

from app.services import locations, weather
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
    query = clean_text(request.args.get("q"), "Search", 80)
    return ok(locations.search(query) if len(query) >= 2 else [])
