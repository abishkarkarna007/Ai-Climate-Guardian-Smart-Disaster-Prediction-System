import numpy as np
import pandas as pd
import pytest

from app.ai_engine.engine import HAZARDS, assess, level_for, risk_fraction
from app.ai_engine.features import FEATURES, build_features, compute_normals, heatwave_days
from app.ai_engine.rules import rule_level
from app.utils.validation import ValidationError, clean_float, clean_text


def test_every_feature_is_produced(sample_frame):
    table = build_features(sample_frame, 13.0, compute_normals(sample_frame))
    for names in FEATURES.values():
        assert set(names) <= set(table.columns)
    assert table["rain_3d"].iloc[10] == pytest.approx(sample_frame["precip"].iloc[8:11].sum())


def test_features_do_not_look_into_the_future(sample_frame):
    full = build_features(sample_frame, 13.0, compute_normals(sample_frame))
    cut = build_features(sample_frame.iloc[:60], 13.0, compute_normals(sample_frame))
    pd.testing.assert_frame_equal(full.iloc[:60], cut)


def test_heatwave_needs_three_hot_days(sample_frame):
    frame = sample_frame.iloc[:10].copy()
    frame["tmax"] = [30, 45, 45, 30, 45, 45, 45, 30, 30, 30]
    normals = {"months": {"6": {"tmax_p95": 40.0}}}
    assert list(np.flatnonzero(heatwave_days(frame, normals))) == [4, 5, 6]


def test_rules_follow_thresholds_and_report_missing_data():
    assert rule_level("flood", {"rain_1d": 10, "rain_3d": 20}) == "Low"
    assert rule_level("flood", {"rain_1d": 210, "rain_3d": 220}) == "Critical"
    assert rule_level("cyclone", {"pressure": 990, "wind": 95}) == "High"
    assert rule_level("wildfire", {"tmax": float("nan"), "rh": 10, "wind": 40}) is None


def test_fallback_is_labelled_and_gives_no_probability(sample_frame, tmp_path):
    results = assess(sample_frame, 92, 13.0, None, tmp_path, relief=200.0)
    assert [r["hazard"] for r in results] == list(HAZARDS)
    for result in results:
        assert result["method"] == "rule" and result["score"] is None
    drought = next(r for r in results if r["hazard"] == "drought")
    assert drought["level"] == "Unknown"  # no climatology: says so instead of guessing


def test_missing_inputs_are_reported(sample_frame, tmp_path):
    frame = sample_frame.copy()
    frame["soil"] = np.nan
    landslide = next(r for r in assess(frame, 92, 13.0, None, tmp_path) if r["hazard"] == "landslide")
    assert "Soil moisture" in landslide["missing_inputs"] and landslide["data_completeness"] < 1


def test_level_scale():
    levels = {"moderate": 0.3, "high": 0.5, "critical": 0.8}
    assert [level_for(s, levels) for s in (0.1, 0.3, 0.5, 0.9)] == ["Low", "Moderate", "High", "Critical"]
    assert risk_fraction(0.5, "High", levels) == pytest.approx(0.5)


def test_validation_helpers():
    assert clean_text(" <b>Chennai</b> ", "name") == "bChennai/b"
    for bad in ("abc", None, True, float("nan"), 91):
        with pytest.raises(ValidationError):
            clean_float(bad, "lat", -90, 90)
