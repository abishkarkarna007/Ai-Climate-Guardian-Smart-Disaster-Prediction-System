"""Steps 2-4 - preprocessing, missing values and feature engineering.

Turns the collected tables into one (X, y, groups, dates) set per hazard.

Missing values: features are left as NaN. Rows are dropped only when the
hazard's core inputs are missing; gradient boosting handles other gaps natively
and the other algorithms use median imputation inside their pipeline.
"""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from app.ai_engine.features import FEATURES, build_features, heatwave_days
from app.ai_engine.rules import CORE_INPUTS
from ml_pipeline.sites import SITES

PROCESSED = Path(__file__).resolve().parent.parent / "datasets" / "processed"
TEST_FROM = pd.Timestamp("2022-01-01")


@dataclass
class Dataset:
    hazard: str
    X: pd.DataFrame
    y: np.ndarray
    groups: np.ndarray
    test_mask: np.ndarray
    label_source: str
    predicts: str
    score_meaning: str
    split: str


CALIBRATED = "Estimated frequency of the labelled outcome in the training sites."
CASE_CONTROL = ("Relative similarity to weather that preceded real events (trained on a 1:2 "
                "event/non-event sample). It is NOT the real-world probability of an event.")


def _site_tables():
    daily = pd.read_csv(PROCESSED / "site_daily.csv.gz", parse_dates=["date"])
    normals = json.loads((PROCESSED / "normals.json").read_text(encoding="utf-8"))
    for site in SITES:
        frame = daily[daily["site"] == site["key"]].sort_values("date").reset_index(drop=True)
        if not frame.empty:
            yield site, frame, normals[site["key"]], build_features(frame, site["lat"], normals[site["key"]])


def _future_any(flags: pd.Series, first: int, last: int) -> pd.Series:
    """1 if any flag is set between t+first and t+last; NaN when unknown."""
    shifted = pd.concat([flags.astype(float).shift(-k) for k in range(first, last + 1)], axis=1)
    return shifted.max(axis=1).where(shifted.notna().all(axis=1))


def _finish(hazard, parts, **meta) -> Dataset:
    table = pd.concat(parts, ignore_index=True)
    table = table.dropna(subset=["label", *CORE_INPUTS[hazard]])
    return Dataset(hazard, table[FEATURES[hazard]].astype(float), table["label"].to_numpy(int),
                   table["group"].to_numpy(), (table["date"] >= TEST_FROM).to_numpy(),
                   split=f"Time split: train 2016-2021, test {TEST_FROM.year}-2024", **meta)


def flood() -> Dataset:
    parts = []
    for site, frame, normals, features in _site_tables():
        if not site.get("river") or not normals.get("discharge_p95"):
            continue
        high = frame["discharge"] >= normals["discharge_p95"]
        label = _future_any(high.where(frame["discharge"].notna()).fillna(0), 1, 3)
        parts.append(features.assign(label=label, group=site["key"]))
    return _finish("flood", parts,
                   label_source="GloFAS river discharge (proxy label, not surveyed flood damage)",
                   predicts="River flow above the site's 95th percentile within the next 3 days",
                   score_meaning=CALIBRATED)


def heatwave() -> Dataset:
    parts = []
    for site, frame, normals, features in _site_tables():
        label = _future_any(heatwave_days(frame, normals), 1, 3)
        parts.append(features.assign(label=label, group=site["key"]))
    return _finish("heatwave", parts,
                   label_source="Definition applied to ERA5: 3+ days at or above max(monthly p95, 30 °C)",
                   predicts="A heatwave day within the next 3 days", score_meaning=CALIBRATED)


def cyclone() -> Dataset:
    storms = pd.read_csv(PROCESSED / "storm_days.csv", parse_dates=["date"])
    parts = []
    for site, frame, _, features in _site_tables():
        if not site.get("coastal"):
            continue
        hit = frame["date"].isin(storms.loc[storms["site"] == site["key"], "date"])
        parts.append(features.assign(label=_future_any(hit, 0, 1), group=site["key"]))
    return _finish("cyclone", parts, label_source="NOAA IBTrACS best tracks",
                   predicts="Tropical storm (34 kt or more) within 250 km today or tomorrow",
                   score_meaning=CALIBRATED)


def drought() -> Dataset:
    labels = pd.read_csv(PROCESSED / "drought_labels.csv", parse_dates=["date"])
    parts = []
    for site, _, _, features in _site_tables():
        if not site.get("fips"):
            continue
        weekly = features.merge(labels[labels["site"] == site["key"]][["date", "d2_area"]], on="date")
        parts.append(weekly.assign(label=(weekly["d2_area"] >= 50).astype(float), group=site["key"]))
    return _finish("drought", parts, label_source="US Drought Monitor weekly county statistics",
                   predicts="Severe drought (D2 or worse) over at least half of the county",
                   score_meaning=CALIBRATED)


def _events(hazard: str, label_source: str, predicts: str) -> Dataset:
    windows = pd.read_csv(PROCESSED / f"{hazard}_windows.csv.gz", parse_dates=["date"])
    rows = []
    for _, frame in windows.groupby("sample", sort=False):
        features = build_features(frame, frame["latitude"].iloc[0])
        rows.append(features.iloc[[-1]].assign(label=frame["label"].iloc[0], group=frame["group"].iloc[0]))
    table = pd.concat(rows, ignore_index=True).dropna(subset=CORE_INPUTS[hazard])
    groups = table["group"].to_numpy()
    # Hold out whole events (with their matched non-events) to avoid leakage.
    unique = np.random.default_rng(42).permutation(np.unique(groups))
    held_out = set(unique[: len(unique) // 4])
    return Dataset(hazard, table[FEATURES[hazard]].astype(float), table["label"].to_numpy(int), groups,
                   np.array([g in held_out for g in groups]), label_source, predicts, CASE_CONTROL,
                   "Grouped split: 25 % of event locations held out")


def landslide() -> Dataset:
    return _events("landslide", "NASA Global Landslide Catalog (rainfall-triggered, 2008-2016)",
                   "Weather resembling that before reported rainfall-triggered landslides")


def wildfire() -> Dataset:
    return _events("wildfire", "NASA EONET wildfire events (2018-2024, mostly United States)",
                   "Weather resembling that on days large wildfires were reported")


BUILDERS = {"flood": flood, "drought": drought, "landslide": landslide, "cyclone": cyclone,
            "heatwave": heatwave, "wildfire": wildfire}
