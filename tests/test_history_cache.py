from app.services import weather
from app.services.http import UpstreamError


def test_history_saved_yesterday_is_served_when_the_archive_refuses(app, monkeypatch):
    daily = {"time": ["2000-01-01"], "temperature_2m_max": [20.0], "temperature_2m_min": [10.0],
             "precipitation_sum": [1.0]}
    with app.app_context():
        monkeypatch.setattr(weather, "fetch_json",
                            lambda *a, **k: ({"daily": daily}, {"fetched_at": "x", "stale": False}))
        weather.monthly_history(27.7, 85.32, 8)

        def refuse(*args, **kwargs):
            raise UpstreamError("daily request limit reached")

        monkeypatch.setattr(weather, "fetch_json", refuse)
        frame, meta = weather.monthly_history(27.7, 85.32, 8)
    assert meta["stale"] is True and frame["tmax"].tolist() == [20.0]
