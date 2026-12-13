"""Server-rendered HTML pages."""
from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.ai_engine.recommendations import LANGUAGES
from app.services import geo

bp = Blueprint("pages", __name__)


@bp.get("/")
@login_required
def dashboard():
    return render_template("dashboard.html", languages=LANGUAGES, default_location=geo.default_location())


@bp.get("/login")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))
    return render_template("auth.html", mode="login")


@bp.get("/register")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))
    return render_template("auth.html", mode="register")
