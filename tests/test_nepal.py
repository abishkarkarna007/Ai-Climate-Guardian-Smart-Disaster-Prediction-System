"""Nepal data stays exact; other countries are supported without borrowing it."""
import pandas as pd
import pytest

from app.ai_engine.engine import assess
from app.ai_engine.rules import rule_level
from app.services import geo, history, weather
from config import BASE_DIR
from ml_pipeline.sites import MONITORED, WORLD

def test_every_monitored_nepal_site_is_inside_nepal():
    assert len(MONITORED) >= 20
    assert all(geo.in_nepal(s["lat"], s["lon"]) for s in MONITORED)
    assert not any(geo.in_nepal(s["lat"], s["lon"]) for s in WORLD)


def test_any_country_is_accepted_but_bad_coordinates_are_not(user_client, monkeypatch):
    monkeypatch.setattr(weather, "current_weather", lambda lat, lon: {"temperature": 1})
    assert user_client.get("/api/weather/current?lat=51.5&lon=-0.12").status_code == 200
    assert user_client.get("/api/weather/current?lat=91&lon=0").status_code == 400


def test_gazetteer_covers_provinces_districts_and_listed_places():
    types = [p["type"] for p in geo.places()]
    assert types.count("province") == 7 and types.count("district") == 77 and types.count("municipality") > 700
    for name in ("Kathmandu", "Pokhara", "Chitwan", "Lalitpur", "Bhaktapur", "Biratnagar", "Birgunj", "Butwal",
                 "Bharatpur", "Hetauda", "Dharan", "Janakpur", "Nepalgunj", "Dhangadhi", "Lumbini", "Mustang",
                 "Gorkha", "Sindhupalchok", "Dolakha", "Solukhumbu"):
        assert geo.search(name), name


def test_search_finds_nepal_first_and_other_countries(user_client, monkeypatch):
    def fake(url, params, **kwargs):
        rows = [{"name": "Chennai", "latitude": 13.08, "longitude": 80.27, "country": "India",
                 "country_code": "IN"}] if params["name"] == "Chennai" else []
        return {"results": rows}, {}

    monkeypatch.setattr(geo, "fetch_json", fake)
    found = user_client.get("/api/locations/search?q=kath").json["data"]
    assert found[0]["name"] == "Kathmandu" and found[0]["country"] == "Nepal"
    assert user_client.get("/api/locations/search?q=Chennai").json["data"][0]["country"] == "India"


def test_resolve_names_nepal_towns_and_keeps_foreign_positions(user_client):
    inside = user_client.get("/api/locations/resolve?lat=28.21&lon=83.99").json["data"]
    assert inside["inside_nepal"] and inside["nearest"]["district"] == "Kaski"
    outside = user_client.get("/api/locations/resolve?lat=13.08&lon=80.27").json["data"]
    assert outside["inside_nepal"] is False and outside["nearest"]["latitude"] == 13.08


def test_monitored_list_covers_nepal_and_world(user_client):
    names = [r["location"]["name"] for r in user_client.get("/api/disasters/map").json["data"]["risk"]]
    assert {"Kathmandu", "London"} <= set(names) and len(names) == len(MONITORED) + len(WORLD)


def test_nepal_records_are_not_applied_abroad(monkeypatch):
    def fake(url, params, **kwargs):
        if url.endswith("count"):
            return {"count": 3}, {}
        return {"features": []}, {}

    monkeypatch.setattr(history, "fetch_json", fake)
    assert history.local_records(BASE_DIR / "datasets", 51.5, -0.12) == {}
    result = history.earthquake_assessment(BASE_DIR / "datasets", 51.5, -0.12)
    assert result["level"] == "Low" and result["history"][0].startswith("3 earthquakes")


def test_earthquake_entry_is_history_not_prediction(tmp_path):
    missing = history.earthquake_assessment(tmp_path, 27.7, 85.3)
    assert missing["level"] == "Unknown" and missing["score"] is None
    real = history.earthquake_assessment(BASE_DIR / "datasets", 27.7, 85.3)
    assert real["method"] == "history" and real["level"] == "Critical" and real["history"]
    assert "cannot be predicted" in real["notes"][0]


def test_storm_rule_uses_wind_rain_and_thunder():
    calm = {"wind": 10, "rain_1d": 0}
    assert rule_level("cyclone", calm) == "Low"
    assert rule_level("cyclone", {**calm, "wcode": 95}) == "Moderate"
    assert rule_level("cyclone", {**calm, "rain_1d": 70}) == "High"
    assert rule_level("cyclone", {**calm, "gust": 95}) == "Critical"


def _cold_dry_windy_days():
    days = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=40)})
    for column, value in (("precip", 0.0), ("soil", 0.1), ("rh", 15.0), ("pressure", 1015.0),
                          ("wind", 45.0), ("tmax", 9.0), ("tmin", -3.0), ("wcode", 0), ("gust", 60.0)):
        days[column] = value
    return days


def test_cold_places_never_get_a_high_fire_level(tmp_path):
    results = assess(_cold_dry_windy_days(), 33, 28.8, None, tmp_path)
    fire = next(r for r in results if r["hazard"] == "wildfire")
    assert fire["level"] == "Moderate" and all(d["level"] != "High" for d in fire["daily"])


def test_nepal_models_are_not_used_abroad():
    results = assess(_cold_dry_windy_days(), 33, 51.5, None, BASE_DIR / "trained_models", rules_only="Abroad")
    assert all(r["method"] == "rule" and r["score"] is None for r in results)
