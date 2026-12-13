"""Predictions, alerts, map layers and PDF reports."""
from flask import Blueprint, request, send_file
from flask_login import current_user, login_required

from app.ai_engine.recommendations import LANGUAGES, guidance
from app.ai_engine.rules import LEVELS
from app.extensions import db, limiter
from app.models import Alert, Location, Subscription, iso
from app.services import hazards, weather
from app.services.alerts import run_scan
from app.services.http import UpstreamError
from app.services.prediction import climate_risk_index, latest, predict
from app.services.report import build_pdf
from app.utils.responses import error, ok
from app.utils.validation import clean_text, coordinates, json_body

bp = Blueprint("disasters", __name__, url_prefix="/api/disasters")


def _language(source) -> str:
    chosen = source.get("language") or current_user.language
    return chosen if chosen in LANGUAGES else "en"


def _location(source) -> Location:
    """A stored location if one matches, otherwise a temporary unsaved one."""
    lat, lon = coordinates(source)
    name = clean_text(source.get("name"), "name", 120, required=False) or f"{lat:.2f}, {lon:.2f}"
    country = clean_text(source.get("country"), "country", 80, required=False)
    return Location.query.filter_by(latitude=lat, longitude=lon).first() \
        or Location(name=name, country=country, latitude=lat, longitude=lon, monitored=False)


@bp.post("/predict")
@login_required
@limiter.limit("20 per minute; 200 per hour")
def predict_now():
    data = json_body()
    location = _location(data)
    # Only places that are already tracked have their history stored.
    return ok(predict(location, save=location.id is not None, language=_language(data)))


@bp.get("/predictions")
@login_required
def stored_predictions():
    """Latest stored estimates for monitored and subscribed locations."""
    mine = db.session.query(Subscription.location_id).filter(Subscription.user_id == current_user.id)
    rows = Location.query.filter(db.or_(Location.monitored, Location.id.in_(mine))).order_by(Location.name)
    result = []
    for location in rows:
        items = latest(location.id)
        result.append({
            "location": location.to_dict(),
            "generated_at": iso(items[0].created_at) if items else None,
            "climate_risk_index": climate_risk_index([p.details for p in items]),
            "predictions": [{"hazard": p.hazard, "level": p.level, "score": p.score, "method": p.method,
                             "target_date": p.target_date.isoformat() if p.target_date else None}
                            for p in items],
        })
    return ok(result)


@bp.get("/alerts")
@login_required
def alerts():
    query = Alert.query
    if request.args.get("history") != "1":
        query = query.filter_by(active=True)
    if request.args.get("mine") == "1":
        mine = db.session.query(Subscription.location_id).filter(Subscription.user_id == current_user.id)
        query = query.filter(Alert.location_id.in_(mine))
    items = query.order_by(Alert.created_at.desc()).limit(200).all()
    items.sort(key=lambda a: (a.active, LEVELS.index(a.severity), a.updated_at), reverse=True)
    result = [a.to_dict() for a in items]
    for item in result:
        item["measures"] = guidance(item["disaster_type"], current_user.language)["measures"]
    return ok(result)


@bp.get("/map")
@login_required
def map_layers():
    """Every layer of the risk map. A failed feed is reported, never invented."""
    risk = []
    for location in Location.query.filter_by(monitored=True):
        items = latest(location.id)
        if not items:
            continue
        temps = [p.details.get("tmax_today") for p in items if p.details.get("tmax_today") is not None]
        risk.append({"location": location.to_dict(), "generated_at": iso(items[0].created_at),
                     "tmax_today": temps[0] if temps else None,
                     "hazards": {p.hazard: {"level": p.level, "score": p.score, "method": p.method,
                                            "risk_fraction": p.details.get("risk_fraction")}
                                 for p in items}})
    layers = {"risk": risk}
    for name, loader in (("earthquakes", hazards.earthquakes), ("wildfires", hazards.wildfires),
                         ("official", hazards.official_alerts)):
        try:
            layers[name] = loader()
        except (UpstreamError, KeyError, ValueError):
            layers[name] = {"events": [], "unavailable": True}
    return ok(layers)


@bp.get("/report")
@login_required
@limiter.limit("10 per minute")
def report():
    location = _location(request.args)
    assessment = predict(location, save=False, language="en")
    try:
        current = weather.current_weather(location.latitude, location.longitude)
    except UpstreamError:
        current = None
    return send_file(build_pdf(assessment, current), mimetype="application/pdf",
                     as_attachment=True, download_name="climate-risk-report.pdf")


@bp.post("/scan")
@login_required
@limiter.limit("2 per minute")
def scan():
    if not current_user.is_admin:
        return error("Administrator access required.", 403)
    return ok(run_scan())
