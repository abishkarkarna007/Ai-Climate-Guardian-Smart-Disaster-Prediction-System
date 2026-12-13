import pytest
import requests

from app.services import http


def test_daily_limit_pauses_the_whole_host(app, monkeypatch):
    calls = []

    def refused(url, **kwargs):
        calls.append(url)
        response = requests.Response()
        response.status_code = 429
        response._content = b'{"error":true,"reason":"Daily API request limit exceeded."}'
        return response

    monkeypatch.setattr(http._session, "get", refused)
    with app.app_context():
        for path in ("one", "two", "three"):
            with pytest.raises(http.UpstreamError, match="daily request limit"):
                http.fetch_json(f"https://limited.example.test/{path}")
    assert len(calls) == 1
