from app.models import Alert, Location, Notification
from app.services import alerts


def test_predict_returns_structured_estimates(user_client):
    response = user_client.post("/api/disasters/predict", json={"lat": 27.7017, "lon": 85.3206, "name": "Kathmandu"})
    assert response.status_code == 200
    data = response.json["data"]
    assert data["generated_at"] and data["location"]["name"] == "Kathmandu"
    assert len(data["predictions"]) == 7
    for item in data["predictions"]:
        assert item["level"] in ("Low", "Moderate", "High", "Critical", "Unknown")
        assert item["measures"] and "missing_inputs" in item


def test_predict_validates_coordinates(user_client):
    assert user_client.post("/api/disasters/predict", json={"lat": 200, "lon": 0}).status_code == 400
    assert user_client.get("/api/weather/current?lat=abc&lon=1").status_code == 400


def test_upstream_failure_is_a_clear_503(user_client):
    response = user_client.get("/api/weather/current?lat=28.2&lon=84.0")
    assert response.status_code == 503 and "unavailable" in response.json["error"]


def test_map_reports_unavailable_layers(user_client):
    data = user_client.get("/api/disasters/map").json["data"]
    assert data["earthquakes"] == {"events": [], "unavailable": True}


def test_subscribe_alert_notify_and_resolve(app, user_client, monkeypatch):
    level = {"value": "High"}

    def fake_predict(location, save=True, language="en"):
        return {"predictions": [{"hazard": "flood", "label": "Flood", "level": level["value"], "method": "rule",
                                 "score": None, "factors": [], "notes": [], "target_date": "2000-09-02"}]}

    monkeypatch.setattr(alerts, "predict", fake_predict)
    body = {"lat": 28.0, "lon": 84.5, "name": "Testville"}
    assert user_client.post("/api/user/subscriptions", json=body).status_code == 201
    assert user_client.post("/api/user/subscriptions", json=body).status_code == 409

    with app.app_context():
        location = Location.query.filter_by(name="Testville").one()
        alerts.refresh_location(location, None, None)  # second run must not duplicate
        alert = Alert.query.filter_by(location_id=location.id).one()
        assert alert.source == "rule_estimate" and alert.measures
        assert Notification.query.count() == 1
        level["value"] = "Low"
        alerts.refresh_location(location, None, None)
        assert Alert.query.filter_by(active=True).count() == 0

    assert user_client.get("/api/user/notifications").json["data"]["unread"] == 1
    assert user_client.get("/api/disasters/alerts?history=1").json["data"][0]["active"] is False


def test_pdf_report(user_client):
    response = user_client.get("/api/disasters/report?lat=27.7017&lon=85.3206&name=%3Cscript%3E")
    assert response.status_code == 200 and response.data.startswith(b"%PDF")


def test_dashboard_renders(user_client, admin_client):
    page = user_client.get("/").get_data(as_text=True)
    assert "Nepal risk map" in page and "Administration" not in page
    assert "Administration" in admin_client.get("/").get_data(as_text=True)
