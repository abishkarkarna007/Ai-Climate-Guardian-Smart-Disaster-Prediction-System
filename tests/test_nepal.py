"""The application is restricted to Nepal; these tests hold that boundary."""
import pytest

from app.ai_engine.rules import rule_level
from app.models import Alert, Location
from app.services import geo, history
from app.services.locations import seed_monitored_locations
from app.extensions import db
from config import BASE_DIR
from ml_pipeline.sites import MONITORED

OUTSIDE = {"Chennai": (13.08, 80.27), "Patna": (25.61, 85.14), "Lhasa": (29.65, 91.10),
           "Lucknow": (26.85, 80.95), "Darjeeling": (27.04, 88.26), "London": (51.5, -0.12)}


def test_every_monitored_site_is_inside_nepal():
    assert len(MONITORED) >= 20
    assert all(geo.in_nepal(s["lat"], s["lon"]) for s in MONITORED)


@pytest.mark.parametrize("point", OUTSIDE.values(), ids=OUTSIDE.keys())
def test_places_outside_nepal_are_rejected_everywhere(user_client, point):
    lat, lon = point
    query = f"lat={lat}&lon={lon}"
    responses = [user_client.get(f"/api/weather/current?{query}"), user_client.get(f"/api/weather/forecast?{query}"),
                 user_client.get(f"/api/analytics/historical?{query}"), user_client.get(f"/api/disasters/report?{query}"),
                 user_client.post("/api/disasters/predict", json={"lat": lat, "lon": lon}),
                 user_client.post("/api/user/subscriptions", json={"lat": lat, "lon": lon, "name": "x"})]
    for response in responses:
        assert response.status_code == 400 and "Nepal only" in response.json["error"]


def test_gazetteer_covers_provinces_districts_and_listed_places():
    types = [p["type"] for p in geo.places()]
    assert types.count("province") == 7 and types.count("district") == 77 and types.count("municipality") > 700
    for name in ("Kathmandu", "Pokhara", "Chitwan", "Lalitpur", "Bhaktapur", "Biratnagar", "Birgunj", "Butwal",
                 "Bharatpur", "Hetauda", "Dharan", "Janakpur", "Nepalgunj", "Dhangadhi", "Lumbini", "Mustang",
                 "Gorkha", "Sindhupalchok", "Dolakha", "Solukhumbu"):
        assert geo.search(name), name


def test_search_only_returns_nepal(user_client):
    found = user_client.get("/api/locations/search?q=kath").json["data"]
    assert found[0]["name"] == "Kathmandu" and all(p["country"] == "Nepal" for p in found)
    assert user_client.get("/api/locations/search?q=Chennai").json["data"] == []


def test_resolve_never_substitutes_a_foreign_position(user_client):
    inside = user_client.get("/api/locations/resolve?lat=28.21&lon=83.99").json["data"]
    assert inside["inside_nepal"] and inside["nearest"]["district"] == "Kaski"
    outside = user_client.get("/api/locations/resolve?lat=13.08&lon=80.27").json["data"]
    assert outside["inside_nepal"] is False and "Nepal only" in outside["message"] and "nearest" not in outside


def test_international_rows_from_an_old_database_are_retired(app, user_client):
    with app.app_context():
        old = Location(name="Chennai", country="India", latitude=13.08, longitude=80.27, monitored=True)
        db.session.add(old)
        db.session.flush()
        db.session.add(Alert(location_id=old.id, hazard="flood", severity="High", source="rule_estimate",
                             title="t", explanation="e"))
        db.session.commit()
        seed_monitored_locations()
        assert not old.monitored and Alert.query.filter_by(active=True).count() == 0
    assert user_client.get("/api/disasters/alerts?history=1").json["data"] == []
    names = [r["location"]["name"] for r in user_client.get("/api/disasters/map").json["data"]["risk"]]
    assert "Kathmandu" in names and "Chennai" not in names and len(names) == len(MONITORED)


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
