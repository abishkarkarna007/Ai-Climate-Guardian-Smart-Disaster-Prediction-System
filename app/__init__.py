"""Application factory."""
import logging
import threading
import time
from logging.handlers import RotatingFileHandler

import click
from flask import Flask, redirect, request, url_for
from werkzeug.exceptions import HTTPException

from app.extensions import csrf, db, limiter, login_manager
from app.utils.responses import error
from config import BASE_DIR, Config


def create_app(config_object: type = Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    (BASE_DIR / "instance").mkdir(exist_ok=True)

    _configure_logging(app)
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    from app import models
    from app.routes import register_blueprints

    register_blueprints(app)

    @login_manager.user_loader
    def load_user(user_id: str):
        user = db.session.get(models.User, int(user_id))
        return user if user and user.is_active else None

    @login_manager.unauthorized_handler
    def unauthorized():
        if request.path.startswith("/api/"):
            return error("Authentication required.", 401)
        return redirect(url_for("pages.login"))

    _register_handlers(app)
    _register_commands(app)

    with app.app_context():
        db.create_all()
        from app.services.locations import seed_monitored_locations

        seed_monitored_locations()
    return app


def _configure_logging(app: Flask) -> None:
    if app.testing:
        return
    handler = RotatingFileHandler(BASE_DIR / "instance" / "app.log", maxBytes=1_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("app")
    if not root.handlers:
        root.addHandler(handler)
        root.addHandler(logging.StreamHandler())
    root.setLevel(logging.INFO)


def _register_handlers(app: Flask) -> None:
    from app.services.http import UpstreamError
    from app.utils.validation import ValidationError

    @app.errorhandler(ValidationError)
    def invalid(exc):
        return error(str(exc), 400)

    @app.errorhandler(UpstreamError)
    def upstream(exc):
        app.logger.warning("Upstream failure: %s", exc)
        return error(f"External data source unavailable: {exc}", 503)

    @app.errorhandler(HTTPException)
    def http_error(exc):
        if request.path.startswith("/api/"):
            return error(exc.description, exc.code)
        return exc

    @app.errorhandler(Exception)
    def unexpected(exc):
        app.logger.exception("Unhandled error on %s", request.path)
        return error("Internal server error.", 500)

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net 'wasm-unsafe-eval'; "
            "worker-src 'self' blob: https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src 'self' https://cdn.jsdelivr.net; "
            # Globe imagery and terrain tiles come from Esri.
            "img-src 'self' data: blob: https://cdn.jsdelivr.net https://services.arcgisonline.com; "
            "connect-src 'self' data: blob: https://cdn.jsdelivr.net https://services.arcgisonline.com "
            "https://elevation3d.arcgis.com; frame-ancestors 'none'"
        )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def _register_commands(app: Flask) -> None:
    from app.models import ROLE_ADMIN, User
    from app.utils.validation import clean_email, clean_password

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.password_option()
    def create_admin(email, name, password):
        """Create an administrator (or promote an existing account)."""
        email = clean_email(email)
        user = User.query.filter_by(email=email).first() or User(email=email, name=name.strip())
        user.role = ROLE_ADMIN
        user.set_password(clean_password(password))
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrator ready: {email}")

    @app.cli.command("scan")
    def scan():
        """Run one risk scan of all monitored and subscribed locations."""
        from app.services.alerts import run_scan

        click.echo(run_scan())


def start_scanner(app: Flask) -> None:
    """Scan for risks in the background every ALERT_SCAN_MINUTES."""
    minutes = app.config["ALERT_SCAN_MINUTES"]
    if minutes <= 0:
        return

    def loop():
        from app.services.alerts import run_scan

        time.sleep(3)
        while True:
            with app.app_context():
                try:
                    app.logger.info("Scheduled scan: %s", run_scan())
                except Exception:
                    app.logger.exception("Scheduled scan failed")
            time.sleep(minutes * 60)

    threading.Thread(target=loop, name="risk-scanner", daemon=True).start()
