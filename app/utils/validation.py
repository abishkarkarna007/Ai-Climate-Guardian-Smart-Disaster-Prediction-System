"""Input validation and sanitisation."""
import math
import re
import unicodedata

from flask import request

from app.services import geo

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


class ValidationError(ValueError):
    pass


def json_body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    return data


def clean_text(value, field: str, max_length: int = 120, required: bool = True) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    # Drop control characters and markup brackets; output is also escaped in the UI.
    value = "".join(c for c in value if unicodedata.category(c)[0] != "C" and c not in "<>").strip()
    if required and not value:
        raise ValidationError(f"{field} is required.")
    if len(value) > max_length:
        raise ValidationError(f"{field} must be at most {max_length} characters.")
    return value


def clean_email(value) -> str:
    email = clean_text(value, "Email", 254).lower()
    if not EMAIL_RE.match(email):
        raise ValidationError("Enter a valid email address.")
    return email


def clean_password(value) -> str:
    if not isinstance(value, str) or not 10 <= len(value) <= 128:
        raise ValidationError("Password must be 10 to 128 characters.")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValidationError("Password must contain letters and numbers.")
    return value


def clean_float(value, field: str, low: float, high: float) -> float:
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} is required and must be a number.") from None
    if not math.isfinite(number) or not low <= number <= high:
        raise ValidationError(f"{field} must be between {low} and {high}.")
    return number


def coordinates(source) -> tuple[float, float]:
    """A point inside Nepal; anything else is rejected."""
    lat, lon = any_coordinates(source)
    if not geo.in_nepal(lat, lon):
        raise ValidationError(geo.OUTSIDE_MESSAGE)
    return lat, lon


def any_coordinates(source) -> tuple[float, float]:
    """A valid point anywhere (only for telling a visitor whether they are in Nepal)."""
    return (round(clean_float(source.get("lat"), "lat", -90, 90), 4),
            round(clean_float(source.get("lon"), "lon", -180, 180), 4))
