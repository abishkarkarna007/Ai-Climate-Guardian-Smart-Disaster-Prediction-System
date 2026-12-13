from app.services import metno, weather
from app.services.http import UpstreamError
from app.services.prediction import predict
from app.models import Location

REAL_DAILY_SERIES = weather.daily_series  # the app fixture swaps in sample data


def _step(time, rain, symbol="rain"):
    return {"time": time, "data": {
        "instant": {"details": {"air_temperature": 10.0, "relative_humidity": 80.0, "wind_speed": 5.0,
                                "air_pressure_at_sea_level": 1010.0}},
        "next_6_hours": {"summary": {"symbol_code": symbol}, "details": {"precipitation_amount": rain}}}}


def test_backup_is_used_and_labelled_when_open_meteo_refuses(app, monkeypatch):
    steps = [_step(f"2026-12-{day:02d}T{hour:02d}:00:00Z", 1.0) for day in range(13, 20) for hour in (0, 6, 12, 18)]
    payload = {"geometry": {"coordinates": [0, 0, 20]}, "properties": {"timeseries": steps}}

    def refuse(*args, **kwargs):
        raise UpstreamError("limit")

    monkeypatch.setattr(weather, "fetch_json", refuse)
    monkeypatch.setattr(weather, "daily_series", REAL_DAILY_SERIES)
    monkeypatch.setattr(metno, "fetch_json", lambda *a, **k: (payload, {"fetched_at": "x", "stale": False}))
    with app.app_context():
        current = weather.current_weather(51.5, 0.0)
        report = predict(Location(name="x", latitude=51.5, longitude=0.0), save=False)
    assert current["source"] == "MET Norway" and current["wind_speed"] == 18.0
    assert "MET Norway" in report["data"]["source"]
    levels = {p["hazard"]: (p["level"], p["method"]) for p in report["predictions"]}
    assert levels["flood"] == ("Low", "rule") and levels["drought"][0] == "Unknown"
