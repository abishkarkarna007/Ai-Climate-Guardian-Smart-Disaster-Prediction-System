"""Early-warning generation, de-duplication and delivery."""
import logging
import threading
import time
from datetime import datetime

from app.ai_engine.engine import FEATURE_LABELS
from app.ai_engine.recommendations import guidance
from app.ai_engine.rules import LEVELS
from app.extensions import db
from app.models import Alert, Location, Notification, Subscription, utcnow
from app.services import geo, hazards, locations as places, notify
from app.services.http import UpstreamError
from app.services.prediction import predict

log = logging.getLogger(__name__)
_scan_lock = threading.Lock()

ALERT_FROM = LEVELS.index("High")
QUAKE_RADIUS_KM, OFFICIAL_RADIUS_KM = 300, 500


def run_scan() -> dict:
    """Assess every monitored or subscribed location and refresh the alerts."""
    if not _scan_lock.acquire(blocking=False):
        return {"status": "already_running"}
    try:
        subscribed = db.session.query(Subscription.location_id)
        locations = places.tracked(db.or_(Location.monitored, Location.id.in_(subscribed)))
        quakes, official = _observed_feeds()
        scanned, failed = 0, 0
        for location in locations:
            try:
                refresh_location(location, quakes, official)
                scanned += 1
            except UpstreamError as exc:
                failed += 1
                log.warning("Scan skipped %s: %s", location.name, exc)
            except Exception:
                failed += 1
                db.session.rollback()
                log.exception("Scan failed for %s", location.name)
        return {"status": "completed", "scanned": scanned, "failed": failed,
                "active_alerts": Alert.query.filter_by(active=True).count()}
    finally:
        _scan_lock.release()


def _observed_feeds() -> tuple[list, list]:
    """(earthquakes, official alerts); None means the feed could not be read."""
    try:
        quakes = hazards.earthquakes()["events"]
    except UpstreamError:
        quakes = None
    try:
        official = hazards.official_alerts()["events"]
    except (UpstreamError, KeyError):
        official = None
    return quakes, official


def refresh_location(location: Location, quakes: list | None, official: list | None) -> dict:
    """Run a prediction for one location and sync its alerts with reality."""
    report = predict(location)
    warranted = [_from_prediction(location, p) for p in report["predictions"]
                 if p["method"] != "history"  # past seismicity is not a warning
                 and p["level"] in LEVELS and LEVELS.index(p["level"]) >= ALERT_FROM]
    managed = ["ml_estimate", "rule_estimate"]
    if quakes is not None:
        managed.append("observed")
        warranted += _from_quakes(location, quakes)
    if official is not None:
        managed.append("official")
        warranted += _from_official(location, official)
    _sync(location, warranted, managed)
    return report


def _from_prediction(location: Location, prediction: dict) -> dict:
    method = prediction["method"]
    factors = ", ".join(
        f"{f['label'].lower()} {f['value']} {f['unit']}".strip()
        for f in prediction["factors"] if f["effect"] > 0 and f["feature"] in FEATURE_LABELS)
    explanation = ("Machine-learning estimate" if method == "ml" else "Rule-based estimate")
    if prediction["score"] is not None:
        explanation += f" (model score {prediction['score']:.2f})"
    explanation += f". Main drivers: {factors}." if factors else "."
    if prediction["notes"]:
        explanation += " " + " ".join(prediction["notes"])
    return {"hazard": prediction["hazard"], "severity": prediction["level"],
            "source": f"{method}_estimate",
            "title": f"{prediction['level']} {prediction['label'].lower()} risk near {location.name}",
            "explanation": explanation,
            "timeframe": f"Forecast weather for {prediction['target_date']}"
            if prediction["target_date"] else None}


def _from_quakes(location: Location, quakes: list) -> list[dict]:
    cutoff = time.time() - 86400
    nearby = []
    for quake in quakes:
        # quake["time"] carries its UTC offset, so timestamp() is unambiguous.
        if (quake["magnitude"] or 0) < 5 or datetime.fromisoformat(quake["time"]).timestamp() < cutoff:
            continue
        away = hazards.distance_km(location.latitude, location.longitude,
                                   quake["latitude"], quake["longitude"])
        if away <= QUAKE_RADIUS_KM:
            nearby.append((quake, away))
    if not nearby:
        return []
    quake, away = max(nearby, key=lambda item: item[0]["magnitude"])
    severity = "Critical" if quake["magnitude"] >= 7 else "High" if quake["magnitude"] >= 6 else "Moderate"
    return [{"hazard": "earthquake", "severity": severity, "source": "observed",
             "title": f"M{quake['magnitude']:.1f} earthquake near {location.name}",
             "explanation": f"USGS recorded it {away:.0f} km away: {quake['place']}. "
                            "This already happened; earthquakes are not predicted.",
             "timeframe": f"Occurred {quake['time']}"}]


def _from_official(location: Location, events: list) -> list[dict]:
    result = {}
    for event in events:
        if event["level"] not in ("Orange", "Red") or event["hazard"] == "earthquake":
            continue
        if "Nepal" not in event["country"] and not geo.in_nepal(event["latitude"], event["longitude"]):
            continue
        away = hazards.distance_km(location.latitude, location.longitude,
                                   event["latitude"], event["longitude"])
        if away > OFFICIAL_RADIUS_KM:
            continue
        severity = "Critical" if event["level"] == "Red" else "High"
        result[event["hazard"]] = {
            "hazard": event["hazard"], "severity": severity, "source": "official",
            "title": f"GDACS {event['level']} alert: {event['name']}"[:200],
            "explanation": f"Official GDACS alert centred {away:.0f} km from {location.name}. "
                           f"{event['detail']}".strip(),
            "timeframe": f"{event['from']} to {event['to']}"[:80] if event.get("from") else None}
    return list(result.values())


def _sync(location: Location, warranted: list[dict], managed: list[str]) -> None:
    existing = {(a.hazard, a.source): a
                for a in Alert.query.filter_by(location_id=location.id, active=True)}
    keep = set()
    notify_queue = []
    for item in warranted:
        key = (item["hazard"], item["source"])
        keep.add(key)
        alert = existing.get(key)
        escalated = alert is None or LEVELS.index(item["severity"]) > LEVELS.index(alert.severity)
        if alert is None:
            alert = Alert(location_id=location.id, hazard=item["hazard"], source=item["source"])
            db.session.add(alert)
        advice = guidance(item["hazard"])
        alert.severity, alert.title = item["severity"], item["title"]
        alert.explanation, alert.timeframe = item["explanation"], item["timeframe"]
        alert.measures = advice["measures"]
        alert.updated_at = utcnow()
        if escalated:
            notify_queue.append(alert)
    for key, alert in existing.items():
        if key not in keep and alert.source in managed:
            alert.active, alert.updated_at = False, utcnow()
    db.session.commit()
    for alert in notify_queue:
        _deliver(alert)


def _deliver(alert: Alert) -> None:
    for subscription in Subscription.query.filter_by(location_id=alert.location_id):
        _notify_user(subscription.user, alert)
    db.session.commit()


def _notify_user(user, alert: Alert) -> None:
    if not user.active:
        return
    note = Notification(user_id=user.id, alert_id=alert.id)
    advice = guidance(alert.hazard, user.language)
    body = (f"{alert.title}\nSeverity: {alert.severity}\n{alert.explanation}\n\n"
            + "\n".join(f"- {m}" for m in advice["measures"])
            + "\n\nFollow official instructions from local authorities.")
    if user.email_alerts:
        note.email_status = notify.send_email(user.email, f"[Climate Guardian] {alert.title}", body)
    if user.sms_alerts and user.phone:
        note.sms_status = notify.send_sms(user.phone, f"{alert.title}. {advice['measures'][0]}")
    db.session.add(note)


def notify_existing(user, location_id: int) -> None:
    """Give a new subscriber the alerts that are already active."""
    for alert in Alert.query.filter_by(location_id=location_id, active=True):
        if not Notification.query.filter_by(user_id=user.id, alert_id=alert.id).first():
            _notify_user(user, alert)
    db.session.commit()
