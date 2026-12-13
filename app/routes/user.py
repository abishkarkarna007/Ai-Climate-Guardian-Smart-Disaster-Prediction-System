"""Profile, location subscriptions and notifications of the signed-in user."""
from flask import Blueprint
from flask_login import current_user, login_required

from app.ai_engine.recommendations import LANGUAGES
from app.extensions import db, limiter
from app.models import Notification, Subscription, iso
from app.services import locations, notify
from app.services.alerts import notify_existing, refresh_location
from app.services.http import UpstreamError
from app.utils.responses import error, ok
from app.utils.validation import (PHONE_RE, ValidationError, clean_password, clean_text, coordinates,
                                  json_body)

bp = Blueprint("user", __name__, url_prefix="/api/user")
MAX_SUBSCRIPTIONS = 10


@bp.get("/profile")
@login_required
def profile():
    data = current_user.to_dict()
    data["channels"] = {"email_configured": notify.email_enabled(), "sms_configured": notify.sms_enabled()}
    return ok(data)


@bp.patch("/profile")
@login_required
def update_profile():
    data = json_body()
    if "name" in data:
        current_user.name = clean_text(data["name"], "Name", 80)
    if "language" in data:
        if data["language"] not in LANGUAGES:
            raise ValidationError("Unsupported language.")
        current_user.language = data["language"]
    if "phone" in data:
        phone = clean_text(data["phone"], "Phone", 20, required=False).replace(" ", "")
        if phone and not PHONE_RE.match(phone):
            raise ValidationError("Phone must be in international format, e.g. +919876543210.")
        current_user.phone = phone or None
    for flag in ("email_alerts", "sms_alerts"):
        if flag in data:
            setattr(current_user, flag, data[flag] is True)
    db.session.commit()
    return ok(current_user.to_dict())


@bp.post("/password")
@login_required
@limiter.limit("5 per minute")
def change_password():
    data = json_body()
    if not current_user.check_password(str(data.get("current_password", ""))[:128]):
        return error("Current password is incorrect.", 403)
    current_user.set_password(clean_password(data.get("new_password")))
    db.session.commit()
    return ok()


@bp.get("/subscriptions")
@login_required
def subscriptions():
    return ok([dict(s.location.to_dict(), subscription_id=s.id) for s in current_user.subscriptions])


@bp.post("/subscriptions")
@login_required
@limiter.limit("10 per minute")
def subscribe():
    data = json_body()
    lat, lon = coordinates(data)
    name = clean_text(data.get("name"), "name", 120)
    country = clean_text(data.get("country"), "country", 80, required=False)
    if len(current_user.subscriptions) >= MAX_SUBSCRIPTIONS:
        return error(f"You can follow at most {MAX_SUBSCRIPTIONS} locations.", 409)
    location = locations.get_or_create(lat, lon, name, country)
    if Subscription.query.filter_by(user_id=current_user.id, location_id=location.id).first():
        return error("You already follow this location.", 409)
    db.session.add(Subscription(user_id=current_user.id, location_id=location.id))
    db.session.commit()
    notify_existing(current_user, location.id)
    try:  # assess immediately so the new subscriber sees current risk
        refresh_location(location, None, None)
    except UpstreamError:
        pass  # the next scheduled scan will retry
    return ok(location.to_dict(), 201)


@bp.delete("/subscriptions/<int:subscription_id>")
@login_required
def unsubscribe(subscription_id: int):
    subscription = Subscription.query.filter_by(id=subscription_id, user_id=current_user.id).first()
    if not subscription:
        return error("Subscription not found.", 404)
    db.session.delete(subscription)
    db.session.commit()
    return ok()


@bp.get("/notifications")
@login_required
def notifications():
    rows = (Notification.query.filter_by(user_id=current_user.id)
            .order_by(Notification.created_at.desc()).limit(100).all())
    return ok({"unread": sum(not n.read for n in rows), "items": [
        {"id": n.id, "read": n.read, "created_at": iso(n.created_at), "email_status": n.email_status,
         "sms_status": n.sms_status, "alert": n.alert.to_dict()} for n in rows]})


@bp.post("/notifications/read")
@login_required
def mark_read():
    Notification.query.filter_by(user_id=current_user.id, read=False).update({"read": True})
    db.session.commit()
    return ok()
