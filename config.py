"""Application configuration, read from environment variables (.env)."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _secret_key() -> str:
    """Use SECRET_KEY, or create a private random one for local development."""
    if os.getenv("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = BASE_DIR / "instance" / "secret_key"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        return "sqlite:///" + (BASE_DIR / "instance" / "climate_guardian.db").as_posix()
    # Accept the short form that hosting providers hand out.
    return url.replace("postgres://", "postgresql://", 1)


class Config:
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024

    RATELIMIT_DEFAULT = "240 per minute"
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")

    MODEL_DIR = BASE_DIR / "trained_models"
    DATA_DIR = BASE_DIR / "datasets"

    # Optional integrations. Empty means "disabled" and the UI says so.
    GOOGLE_WEATHER_API_KEY = os.getenv("GOOGLE_WEATHER_API_KEY", "")
    OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")
    FIRMS_MAP_KEY = os.getenv("FIRMS_MAP_KEY", "")
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "")
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")

    # Minutes between automatic risk scans. 0 disables the background scanner.
    ALERT_SCAN_MINUTES = int(os.getenv("ALERT_SCAN_MINUTES", "60"))


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    ALERT_SCAN_MINUTES = 0
    GOOGLE_WEATHER_API_KEY = ""
    OPENWEATHER_API_KEY = ""
    FIRMS_MAP_KEY = ""
    SMTP_HOST = ""
    TWILIO_ACCOUNT_SID = ""
