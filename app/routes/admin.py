"""Administrator functions: users, datasets, models and system statistics."""
import json
import logging
import subprocess
import sys
import threading

from flask import Blueprint, current_app
from flask_login import current_user

from app.extensions import db, limiter
from app.models import ROLE_ADMIN, ROLE_USER, Alert, Notification, Prediction, Subscription, User
from app.services import locations
from app.utils.responses import error, ok
from app.utils.security import admin_required
from app.utils.validation import ValidationError, json_body
from config import BASE_DIR

bp = Blueprint("admin", __name__, url_prefix="/api/admin")
log = logging.getLogger(__name__)
_training = {"running": False, "last_result": None}


@bp.get("/stats")
@admin_required
def stats():
    return ok({"users": User.query.count(), "monitored_locations": len(locations.monitored()),
               "subscriptions": Subscription.query.count(), "predictions_stored": Prediction.query.count(),
               "active_alerts": Alert.query.filter_by(active=True).count(),
               "alerts_total": Alert.query.count(), "notifications_sent": Notification.query.count()})


@bp.get("/users")
@admin_required
def users():
    return ok([u.to_dict() for u in User.query.order_by(User.id)])


@bp.patch("/users/<int:user_id>")
@admin_required
def update_user(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        return error("User not found.", 404)
    if user.id == current_user.id:
        return error("You cannot change your own role or status.", 409)
    data = json_body()
    if "role" in data:
        if data["role"] not in (ROLE_ADMIN, ROLE_USER):
            raise ValidationError("Unknown role.")
        user.role = data["role"]
    if "active" in data:
        user.active = data["active"] is True
    db.session.commit()
    log.info("Admin %s updated user %s", current_user.id, user.id)
    return ok(user.to_dict())


@bp.get("/datasets")
@admin_required
def datasets():
    root = current_app.config["DATA_DIR"]
    files = []
    for folder in ("processed", "sample"):
        for path in sorted((root / folder).glob("*")):
            if path.is_file():
                files.append({"name": f"{folder}/{path.name}", "size_kb": round(path.stat().st_size / 1024, 1)})
    return ok(files)


@bp.get("/models")
@admin_required
def models():
    path = current_app.config["MODEL_DIR"] / "metrics.json"
    metrics = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return ok({"models": metrics, "training": _training})


@bp.post("/models/retrain")
@admin_required
@limiter.limit("2 per hour")
def retrain():
    """Retrain from the processed datasets in a separate process."""
    if _training["running"]:
        return error("Training is already running.", 409)
    _training.update(running=True, last_result=None)

    def work():
        try:
            done = subprocess.run([sys.executable, "-m", "ml_pipeline.train"], cwd=BASE_DIR,
                                  capture_output=True, text=True, timeout=1800, check=False)
            _training["last_result"] = "succeeded" if done.returncode == 0 else "failed"
            if done.returncode != 0:
                log.error("Retraining failed: %s", done.stderr[-2000:])
        except (OSError, subprocess.SubprocessError):
            log.exception("Retraining failed")
            _training["last_result"] = "failed"
        finally:
            _training["running"] = False

    threading.Thread(target=work, daemon=True).start()
    log.info("Admin %s started retraining", current_user.id)
    return ok(_training, 202)
