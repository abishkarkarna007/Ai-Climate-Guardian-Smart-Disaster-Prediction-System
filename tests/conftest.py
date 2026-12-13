"""Fixtures. Tests never touch the network: external data comes from the labelled sample."""
from pathlib import Path

import pandas as pd
import pytest

from app import create_app
from app.extensions import db
from app.models import ROLE_ADMIN, User
from config import TestConfig

SAMPLE = Path(__file__).resolve().parent.parent / "datasets" / "sample" / "SAMPLE_synthetic_daily_weather.csv"
PASSWORD = "Test-password-123"


@pytest.fixture
def sample_frame():
    return pd.read_csv(SAMPLE, parse_dates=["date"])


@pytest.fixture
def app(tmp_path, monkeypatch, sample_frame):
    class Config(TestConfig):
        MODEL_DIR = tmp_path  # no trained models: exercises the rule fallback

    from app.services import weather
    from app.services.http import UpstreamError

    from app.services import http

    http._failed.clear()
    http._limited.clear()
    meta = {"fetched_at": "2000-09-01T00:00:00Z", "stale": False}
    monkeypatch.setattr(weather, "daily_series",
                        lambda lat, lon: (sample_frame.drop(columns="discharge"), 92, dict(meta)))
    monkeypatch.setattr(weather, "river_discharge", lambda lat, lon: sample_frame[["date", "discharge"]])
    monkeypatch.setattr(weather, "normals", lambda lat, lon: None)
    monkeypatch.setattr(weather, "local_relief", lambda lat, lon: 5.0)

    def offline(*args, **kwargs):
        raise UpstreamError("offline test")

    monkeypatch.setattr("app.services.http._session.get", offline)
    application = create_app(Config)
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def register(client, email="person@example.test"):
    return client.post("/api/auth/register",
                       json={"email": email, "name": "Test Person", "password": PASSWORD})


@pytest.fixture
def user_client(client):
    assert register(client).status_code == 201
    return client


@pytest.fixture
def admin_client(app):
    with app.app_context():
        admin = User(email="admin@example.test", name="Admin", role=ROLE_ADMIN)
        admin.set_password(PASSWORD)
        db.session.add(admin)
        db.session.commit()
    client = app.test_client()
    assert client.post("/api/auth/login",
                       json={"email": "admin@example.test", "password": PASSWORD}).status_code == 200
    return client
