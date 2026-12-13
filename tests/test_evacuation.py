from app.services import evacuation, geo
from app.services.http import UpstreamError


def test_fire_route_never_heads_downwind_and_falls_back_to_a_straight_line(monkeypatch):
    monkeypatch.setattr(evacuation.weather, "current_weather",
                        lambda lat, lon: {"wind_direction": 270, "wind_speed": 20, "source": "x"})

    def refuse(*args, **kwargs):
        raise UpstreamError("no router")

    monkeypatch.setattr(evacuation, "fetch_json", refuse)
    result = evacuation.plan(27.7017, 85.3206, "wildfire")
    target = result["destination"]
    assert result["movement"]["compass"] == "east" and result["route"]["kind"] == "straight"
    away = evacuation.bearing(27.7017, 85.3206, target["latitude"], target["longitude"])
    assert abs((away - 90 + 180) % 360 - 180) >= 90
    assert geo.distance_km(27.7017, 85.3206, target["latitude"], target["longitude"]) > result["radius_km"]


def test_no_route_is_offered_where_travel_is_the_wrong_advice(user_client, monkeypatch):
    monkeypatch.setattr(evacuation.weather, "current_weather",
                        lambda lat, lon: {"wind_direction": 0, "wind_speed": 5, "source": "x"})
    query = "/api/disasters/evacuation?lat=27.7017&lon=85.3206&hazard="
    for hazard in ("cyclone", "heatwave"):
        data = user_client.get(query + hazard).json["data"]
        assert data["route"] is None and data["advice"]
    assert user_client.get(query + "volcano").status_code == 400
