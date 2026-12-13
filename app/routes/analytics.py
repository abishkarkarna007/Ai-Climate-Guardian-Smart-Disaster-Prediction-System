"""Historical analytics."""
from flask import Blueprint, request
from flask_login import login_required

from app.extensions import limiter
from app.services import analytics
from app.utils.responses import ok
from app.utils.validation import clean_float, coordinates

bp = Blueprint("analytics", __name__, url_prefix="/api/analytics")


@bp.get("/historical")
@login_required
@limiter.limit("20 per minute")
def historical():
    lat, lon = coordinates(request.args)
    years = int(clean_float(request.args.get("years", 8), "years", 2, 10))
    return ok(analytics.historical(lat, lon, years))


@bp.get("/overview")
@login_required
def overview():
    return ok(analytics.overview())
