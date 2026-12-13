"""Registration, login and logout."""
import logging

from flask import Blueprint, session
from flask_login import current_user, login_required, login_user, logout_user
from flask_wtf.csrf import generate_csrf
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, limiter
from app.models import User
from app.utils.responses import error, ok
from app.utils.validation import clean_email, clean_password, clean_text, json_body

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
log = logging.getLogger(__name__)

# Verified when the email is unknown, so response time does not reveal accounts.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


@bp.get("/csrf")
def csrf_token():
    return ok({"csrf_token": generate_csrf()})


@bp.post("/register")
@limiter.limit("5 per minute; 30 per hour")
def register():
    data = json_body()
    email = clean_email(data.get("email"))
    name = clean_text(data.get("name"), "Name", 80)
    password = clean_password(data.get("password"))
    if User.query.filter_by(email=email).first():
        return error("An account with this email already exists.", 409)
    user = User(email=email, name=name)  # always a general user; admins are made via CLI
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    _start_session(user)
    log.info("New account id=%s", user.id)
    return ok(user.to_dict(), 201)


@bp.post("/login")
@limiter.limit("10 per minute; 60 per hour")
def login():
    data = json_body()
    email = clean_email(data.get("email"))
    password = data.get("password")
    if not isinstance(password, str) or len(password) > 128:
        return error("Invalid email or password.", 401)
    user = User.query.filter_by(email=email).first()
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
    if user is None or not user.check_password(password) or not user.active:
        log.warning("Failed login")
        return error("Invalid email or password.", 401)
    _start_session(user)
    return ok(user.to_dict())


@bp.post("/logout")
@login_required
def logout():
    log.info("Logout id=%s", current_user.id)
    logout_user()
    session.clear()
    return ok()


def _start_session(user: User) -> None:
    session.clear()
    session.permanent = True
    login_user(user)
