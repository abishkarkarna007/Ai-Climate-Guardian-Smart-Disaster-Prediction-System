"""Blueprint registration."""
from flask import Flask


def register_blueprints(app: Flask) -> None:
    from app.routes import admin, analytics, auth, disasters, pages, user, weather

    for module in (pages, auth, weather, disasters, analytics, user, admin):
        app.register_blueprint(module.bp)
