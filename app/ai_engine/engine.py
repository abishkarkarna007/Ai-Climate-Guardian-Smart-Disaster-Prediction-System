"""Turns a daily weather table into hazard estimates with explanations."""
import logging
import math
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from app.ai_engine.features import FEATURES, build_features
from app.ai_engine.rules import CORE_INPUTS, LEVELS, rule_level

log = logging.getLogger(__name__)

HAZARDS = {
    "flood": "Flood", "drought": "Drought", "landslide": "Landslide",
    "cyclone": "Severe weather / storm", "heatwave": "Extreme heatwave", "wildfire": "Forest fire",
}

FEATURE_LABELS = {
    "rain_1d": ("Rain today", "mm"), "rain_3d": ("3-day rain", "mm"), "rain_7d": ("7-day rain", "mm"),
    "rain_30d": ("30-day rain", "mm"), "soil": ("Soil moisture", "m³/m³"),
    "soil_7d": ("7-day soil moisture", "m³/m³"), "soil_30d": ("30-day soil moisture", "m³/m³"),
    "rh": ("Humidity", "%"), "rh_7d": ("7-day humidity", "%"), "rh_30d": ("30-day humidity", "%"),
    "discharge_ratio": ("River flow vs. high-flow mark", "×"),
    "discharge_trend": ("River flow 3-day change", "×"),
    "rain30_ratio": ("30-day rain vs. normal", "×"), "rain90_ratio": ("90-day rain vs. normal", "×"),
    "tmax_anom_30d": ("30-day temperature anomaly", "°C"), "soil_anom_30d": ("Soil moisture anomaly", "m³/m³"),
    "dry_days": ("Consecutive dry days", "days"), "pressure": ("Sea-level pressure", "hPa"),
    "pressure_drop_1d": ("Pressure fall (1 day)", "hPa"), "pressure_drop_3d": ("Pressure fall (3 days)", "hPa"),
    "wind": ("Max wind", "km/h"), "wind_3d": ("3-day max wind", "km/h"), "tmax": ("Max temperature", "°C"),
    "tmin": ("Min temperature", "°C"), "tmax_3d": ("3-day max temperature", "°C"),
    "tmax_anom": ("Temperature anomaly", "°C"), "tmax_anom_3d": ("3-day temperature anomaly", "°C"),
    "tmax_excess": ("Above local heat threshold", "°C"), "month_sin": ("Season", ""),
    "month_cos": ("Season", ""), "abs_lat": ("Latitude", "°"), "gust": ("Wind gusts", "km/h"),
}

# No event records exist to train these for Nepal, so they are rules by design.
RULE_ONLY = ("drought", "cyclone")

LANDSLIDE_MIN_RELIEF_M = 30
FIRE_MIN_TMAX_C = 15


@lru_cache(maxsize=16)
def _load(path: str, modified: float):
    return joblib.load(path)


def load_model(model_dir: Path, hazard: str) -> dict | None:
    """Load a model bundle, reloading automatically after retraining."""
    path = Path(model_dir) / f"{hazard}.joblib"
    if not path.exists():
        return None
    try:
        return _load(str(path), path.stat().st_mtime)
    except Exception:  # e.g. built with a different scikit-learn version
        log.exception("Could not load %s; using rule-based fallback", path.name)
        return None


def level_for(score: float, levels: dict) -> str:
    if score >= levels["critical"]:
        return "Critical"
    if score >= levels["high"]:
        return "High"
    return "Moderate" if score >= levels["moderate"] else "Low"


def risk_fraction(score: float | None, level: str, levels: dict | None) -> float | None:
    """Map a hazard onto 0-1 with Moderate=.25, High=.50, Critical=.75."""
    if score is None or not levels:
        return {"Low": 0.1, "Moderate": 0.375, "High": 0.625, "Critical": 0.875}.get(level)
    knots = [(0.0, 0.0), (levels["moderate"], 0.25), (levels["high"], 0.5),
             (levels["critical"], 0.75), (1.0, 1.0)]
    for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
        if score <= x1:
            return y0 + (y1 - y0) * ((score - x0) / (x1 - x0) if x1 > x0 else 1.0)
    return 1.0


def _number(value, digits: int = 3):
    return None if value is None or (isinstance(value, float) and math.isnan(value)) else round(float(value), digits)


def explain(bundle: dict, row: pd.DataFrame, score: float) -> list[dict]:
    """Which inputs move this score most, compared with a typical training day."""
    names = [n for n in bundle["features"] if n not in ("month_sin", "month_cos", "abs_lat")
             and not pd.isna(row.iloc[0][n])]
    if not names:
        return []
    variants = pd.concat([row[bundle["features"]]] * len(names), ignore_index=True)
    for index, name in enumerate(names):
        variants.loc[index, name] = bundle["medians"][name]
    baseline = bundle["model"].predict_proba(variants)[:, 1]
    factors = []
    for name, without in zip(names, baseline):
        effect = score - float(without)
        label, unit = FEATURE_LABELS.get(name, (name, ""))
        factors.append({"feature": name, "label": label, "unit": unit,
                        "value": _number(row.iloc[0][name], 2),
                        "typical": _number(bundle["medians"][name], 2), "effect": round(effect, 3)})
    factors.sort(key=lambda f: abs(f["effect"]), reverse=True)
    return [f for f in factors[:4] if abs(f["effect"]) >= 0.005]


def assess(frame: pd.DataFrame, today: int, latitude: float, normals: dict | None,
           model_dir: Path, relief: float | None = None, rules_only: str | None = None) -> list[dict]:
    """Assess every hazard from ``today`` to the end of the forecast."""
    table = build_features(frame, latitude, normals)
    results = [_assess_one(h, table, today, latitude, normals,
                           None if h in RULE_ONLY or rules_only else load_model(model_dir, h), relief)
               for h in HAZARDS]
    if rules_only:
        for result in results:
            result["notes"] = [f"{rules_only}, so a transparent threshold rule is used here "
                               "(no probability)."] + [
                n for n in result["notes"] if not n.startswith(("No Nepal event", "Trained model unavailable"))]
    return results


def _assess_one(hazard, table, today, latitude, normals, bundle, relief) -> dict:
    # Drought evolves over months, so only today's state is reported.
    days = table.iloc[today:today + 1] if hazard == "drought" else table.iloc[today:]
    wanted = FEATURES[hazard]
    missing = [FEATURE_LABELS.get(n, (n,))[0] for n in wanted if pd.isna(days.iloc[0][n])]
    result = {
        "hazard": hazard, "label": HAZARDS[hazard], "method": "ml" if bundle else "rule",
        "score": None, "level": "Unknown", "target_date": None, "daily": [], "factors": [],
        "missing_inputs": sorted(set(missing)), "notes": [],
        "data_completeness": round(1 - len(missing) / len(wanted), 2), "model": None,
    }
    if bundle:
        result["model"] = {"algorithm": bundle["algorithm"], "roc_auc": bundle["metrics"]["roc_auc"],
                           "trained_at": bundle["trained_at"], "labels": bundle["label_source"],
                           "predicts": bundle["predicts"], "score_meaning": bundle["score_meaning"]}
    elif hazard in RULE_ONLY:
        result["notes"].append("No Nepal event records to learn from: transparent threshold rule (no probability).")
    else:
        result["notes"].append("Trained model unavailable: rule-based fallback in use (no probability).")

    scored = []
    for position in range(len(days)):
        row = days.iloc[[position]]
        values = row.iloc[0].to_dict()
        if any(pd.isna(values.get(n)) for n in CORE_INPUTS[hazard]):
            continue
        by_rule = rule_level(hazard, values)
        score = None
        if bundle:
            score = float(bundle["model"].predict_proba(row[bundle["features"]])[0, 1])
            level = level_for(score, bundle["levels"])
        else:
            level = by_rule
        rule_raised = False
        capped = hazard == "wildfire" and values["tmax"] < FIRE_MIN_TMAX_C \
            and LEVELS.index(level) > LEVELS.index("Moderate")
        if capped:
            level = "Moderate"
        # A forecast that meets a published warning criterion outranks the model.
        if bundle and hazard in ("cyclone", "heatwave", "flood") and by_rule in ("High", "Critical") \
                and LEVELS.index(by_rule) > LEVELS.index(level):
            level, rule_raised = by_rule, True
        scored.append({"position": position, "row": row, "score": score, "level": level,
                       "rule_raised": rule_raised, "capped": capped,
                       "date": values["date"].date().isoformat()})

    if not scored:
        result["notes"].append("Not enough data to assess this hazard here.")
        return result

    peak = max(scored, key=lambda s: (LEVELS.index(s["level"]), s["score"] or 0))
    result.update(level=peak["level"], score=_number(peak["score"]), target_date=peak["date"],
                  daily=[{"date": s["date"], "score": _number(s["score"]), "level": s["level"]}
                         for s in scored])
    if bundle:
        result["factors"] = explain(bundle, peak["row"], peak["score"])
    if peak["rule_raised"]:
        result["notes"].append("Level raised because the forecast meets a published warning threshold.")
    if scored[0]["date"] != peak["date"]:
        result["notes"].append("Peak is based on forecast weather; uncertainty grows with lead time.")

    if peak["capped"]:
        result["notes"].append(f"Too cold for a high fire level (below {FIRE_MIN_TMAX_C} °C), "
                               "so it is limited to Moderate (rule).")
    before = result["level"]
    _domain_checks(result, hazard, normals, relief)
    overridden = peak["rule_raised"] or peak["capped"] or result["level"] != before
    result["risk_fraction"] = risk_fraction(
        None if overridden else result["score"], result["level"],
        bundle["levels"] if bundle else None)
    return result


def _domain_checks(result, hazard, normals, relief) -> None:
    """State where a model is being used outside what it learned from."""
    if hazard == "landslide":
        if relief is None:
            result["notes"].append("Terrain data unavailable: this reflects rainfall triggering only.")
        elif relief < LANDSLIDE_MIN_RELIEF_M:
            result["level"] = "Low"
            result["notes"].append(f"Terrain is nearly flat ({relief:.0f} m relief within about 3 km), "
                                   "so the level is set to Low whatever the rainfall (rule).")
    if hazard == "flood":
        if not (normals or {}).get("discharge_p95"):
            result["notes"].append("No river-flow data: estimate uses rainfall and soil moisture only.")
        elif normals["discharge_p95"] < 10:
            result["notes"].append("No major river nearby: local drainage flooding is not captured well.")
    if hazard == "drought" and not normals:
        result["notes"].append("No local climatology, so drought cannot be judged reliably.")
    if hazard == "wildfire":
        result["notes"].append("Weather conditions only: fuel, vegetation and ignition sources are not modelled.")
