from app.services import weather


def test_google_weather_is_used_when_a_key_is_set(app, monkeypatch):
    now = {"currentTime": "2026-12-13T10:00:00Z", "relativeHumidity": 60,
           "temperature": {"degrees": 18.5}, "airPressure": {"meanSeaLevelMillibars": 1014},
           "wind": {"speed": {"value": 7}}, "weatherCondition": {"description": {"text": "Sunny"}}}
    day = {"displayDate": {"year": 2026, "month": 12, "day": 14}, "maxTemperature": {"degrees": 20},
           "minTemperature": {"degrees": 8}, "daytimeForecast": {"precipitation": {"qpf": {"quantity": 1.5}}},
           "nighttimeForecast": {"wind": {"speed": {"value": 12}}}}

    def fake(url, params, **kwargs):
        assert params["key"] == "test-key"
        return (now if "currentConditions" in url else {"forecastDays": [day]}), {"fetched_at": "x", "stale": False}

    monkeypatch.setattr(weather, "fetch_json", fake)
    monkeypatch.setattr(weather, "air_quality", lambda lat, lon: None)
    with app.app_context():
        app.config["GOOGLE_WEATHER_API_KEY"] = "test-key"
        current = weather.current_weather(27.7, 85.3)
        days = weather.forecast(27.7, 85.3)
    assert current["source"] == "Google Weather" and current["temperature"] == 18.5
    assert days["days"][0] == {"date": "2026-12-14", "conditions": "Unknown", "temp_max": 20, "temp_min": 8,
                               "rainfall": 1.5, "rain_probability": 0, "wind_max": 12}
