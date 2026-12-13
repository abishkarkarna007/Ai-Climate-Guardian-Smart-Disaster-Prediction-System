"""Transparent threshold rules.

Used (1) as a clearly labelled fallback when a trained model is unavailable and
(2) to raise an ML level when the forecast itself meets a published warning
criterion. Rules give a level, never a probability.

Rainfall bands follow the India Meteorological Department 24 h classes (heavy
64.5 mm, very heavy 115.6 mm, extremely heavy 204.5 mm), also a common
reference in neighbouring Nepal. The storm thresholds are this application's own,
chosen for a landlocked, mountainous country; they are not an official scale.
"""
import math

LEVELS = ["Low", "Moderate", "High", "Critical"]
CORE_INPUTS = {
    "flood": ["rain_1d", "rain_3d"],
    "drought": ["rain90_ratio", "soil_30d"],
    "landslide": ["rain_1d", "rain_3d"],
    "cyclone": ["wind", "rain_1d"],
    "heatwave": ["tmax"],
    "wildfire": ["tmax", "rh", "wind"],
}


def _band(value: float, limits: tuple) -> int:
    return sum(value >= limit for limit in limits)


def rule_level(hazard: str, row: dict) -> str | None:
    """Return a level, or None when the inputs needed by the rule are missing."""
    if any(_missing(row.get(name)) for name in CORE_INPUTS[hazard]):
        return None
    if hazard in ("flood", "landslide"):
        index = max(_band(row["rain_1d"], (64.5, 115.6, 204.5)),
                    _band(row["rain_3d"], (115.6, 204.5, 350.0)))
    elif hazard == "drought":
        ratio = row["rain90_ratio"]
        index = 3 if ratio < 0.25 else 2 if ratio < 0.5 else 1 if ratio < 0.75 else 0
    elif hazard == "cyclone":  # severe weather: wind, gusts, cloudburst rain, thunderstorms
        code, gust = row.get("wcode"), row.get("gust")
        thunder = 0 if _missing(code) else 2 if code >= 96 else 1 if code >= 95 else 0
        index = max(_band(row["wind"], (40, 62, 89)), _band(row["rain_1d"], (35.5, 64.5, 115.6)),
                    0 if _missing(gust) else _band(gust, (50, 70, 90)), thunder)
    elif hazard == "heatwave":
        excess = row.get("tmax_excess")
        if _missing(excess):
            index = _band(row["tmax"], (40, 45, 47))
        else:
            index = 0 if excess < -2 else 1 if excess < 0 else 2 if excess < 3 else 3
    else:  # wildfire: "30-30-30" fire weather rule of thumb
        met = (row["tmax"] >= 30) + (row["rh"] <= 30) + (row["wind"] >= 30)
        dry = row.get("rain_7d", 0) < 5
        index = met if dry else max(0, met - 1)
    return LEVELS[int(min(index, 3))]


def _missing(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))
