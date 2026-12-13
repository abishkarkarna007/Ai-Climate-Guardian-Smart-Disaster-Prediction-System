"""Database schema."""
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

ROLE_ADMIN = "admin"
ROLE_USER = "user"


def utcnow() -> datetime:
    """Naive UTC, which SQLite and PostgreSQL both store unambiguously."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") + "Z" if value else None


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default=ROLE_USER)
    active = db.Column(db.Boolean, nullable=False, default=True)
    language = db.Column(db.String(5), nullable=False, default="en")
    phone = db.Column(db.String(20))
    email_alerts = db.Column(db.Boolean, nullable=False, default=False)
    sms_alerts = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    subscriptions = db.relationship("Subscription", backref="user", cascade="all, delete-orphan")

    @property
    def is_active(self) -> bool:
        return self.active

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def to_dict(self) -> dict:
        return {"id": self.id, "email": self.email, "name": self.name, "role": self.role,
                "active": self.active, "language": self.language, "phone": self.phone,
                "email_alerts": self.email_alerts, "sms_alerts": self.sms_alerts,
                "created_at": iso(self.created_at)}


class Location(db.Model):
    """A location the system scans (monitored) or that a user subscribed to."""
    __tablename__ = "locations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    country = db.Column(db.String(80), nullable=False, default="")
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    monitored = db.Column(db.Boolean, nullable=False, default=False)

    __table_args__ = (db.UniqueConstraint("latitude", "longitude", name="uq_location_point"),)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "country": self.country,
                "latitude": self.latitude, "longitude": self.longitude, "monitored": self.monitored}


class Subscription(db.Model):
    __tablename__ = "subscriptions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    location_id = db.Column(db.Integer, db.ForeignKey("locations.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    location = db.relationship("Location")

    __table_args__ = (db.UniqueConstraint("user_id", "location_id", name="uq_subscription"),)


class Prediction(db.Model):
    """One hazard estimate for one location at one moment."""
    __tablename__ = "predictions"

    id = db.Column(db.Integer, primary_key=True)
    location_id = db.Column(db.Integer, db.ForeignKey("locations.id"), index=True)
    hazard = db.Column(db.String(20), nullable=False, index=True)
    score = db.Column(db.Float)  # None when data was insufficient
    level = db.Column(db.String(10), nullable=False)
    method = db.Column(db.String(10), nullable=False)  # "ml" or "rule"
    target_date = db.Column(db.Date)
    details = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    location = db.relationship("Location")


class Alert(db.Model):
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    location_id = db.Column(db.Integer, db.ForeignKey("locations.id"), index=True)
    hazard = db.Column(db.String(20), nullable=False)
    severity = db.Column(db.String(10), nullable=False)
    source = db.Column(db.String(20), nullable=False)  # ml_estimate, rule_estimate, official, observed
    title = db.Column(db.String(200), nullable=False)
    explanation = db.Column(db.Text, nullable=False)
    timeframe = db.Column(db.String(80))  # only when the source supports one
    measures = db.Column(db.JSON, nullable=False, default=list)
    active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    location = db.relationship("Location")

    def to_dict(self) -> dict:
        return {"id": self.id, "disaster_type": self.hazard, "severity": self.severity,
                "source": self.source, "title": self.title, "explanation": self.explanation,
                "timeframe": self.timeframe, "measures": self.measures, "active": self.active,
                "location": self.location.to_dict() if self.location else None,
                "created_at": iso(self.created_at), "updated_at": iso(self.updated_at)}


class Notification(db.Model):
    """Delivery history of an alert to a user."""
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_id = db.Column(db.Integer, db.ForeignKey("alerts.id"), nullable=False)
    read = db.Column(db.Boolean, nullable=False, default=False)
    email_status = db.Column(db.String(20))
    sms_status = db.Column(db.String(20))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    alert = db.relationship("Alert")


class CachedData(db.Model):
    """Last good response per external request, for climatology and fallbacks."""
    __tablename__ = "cached_data"

    key = db.Column(db.String(200), primary_key=True)
    payload = db.Column(db.JSON, nullable=False)
    fetched_at = db.Column(db.DateTime, nullable=False, default=utcnow)
