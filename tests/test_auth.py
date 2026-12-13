from app.models import User
from config import TestConfig
from tests.conftest import PASSWORD, register


def test_register_hashes_password_and_cannot_self_promote(app, client):
    response = client.post("/api/auth/register", json={
        "email": "New@Example.test", "name": "N", "password": PASSWORD, "role": "admin"})
    assert response.status_code == 201
    with app.app_context():
        user = User.query.filter_by(email="new@example.test").one()
        assert user.role == "user"
        assert PASSWORD not in user.password_hash


def test_duplicate_and_weak_input_rejected(client):
    assert register(client).status_code == 201
    assert register(client).status_code == 409
    weak = client.post("/api/auth/register", json={"email": "a@b.test", "name": "A", "password": "short"})
    assert weak.status_code == 400 and weak.json["success"] is False
    bad = client.post("/api/auth/register", json={"email": "nope", "name": "A", "password": PASSWORD})
    assert bad.status_code == 400


def test_login_logout_and_protection(client):
    assert client.get("/api/user/profile").status_code == 401
    register(client)
    assert client.get("/api/user/profile").json["data"]["email"] == "person@example.test"
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/user/profile").status_code == 401
    wrong = client.post("/api/auth/login", json={"email": "person@example.test", "password": "wrong-pass-1"})
    assert wrong.status_code == 401


def test_sql_injection_attempt_is_just_a_bad_login(client):
    register(client)
    response = client.post("/api/auth/login", json={"email": "x'OR'1'='1@a.test", "password": "' OR 1=1 --"})
    assert response.status_code == 401


def test_admin_routes_need_the_role(user_client, admin_client):
    assert user_client.get("/api/admin/users").status_code == 403
    assert user_client.post("/api/disasters/scan", json={}).status_code == 403
    users = admin_client.get("/api/admin/users")
    assert users.status_code == 200 and "password_hash" not in users.get_data(as_text=True)


def test_csrf_is_enforced_outside_tests(app):
    app.config["WTF_CSRF_ENABLED"] = True
    assert TestConfig.WTF_CSRF_ENABLED is False
    client = app.test_client()
    body = {"email": "c@d.test", "name": "C", "password": PASSWORD}
    assert client.post("/api/auth/register", json=body).status_code == 400
    token = client.get("/api/auth/csrf").json["data"]["csrf_token"]
    assert client.post("/api/auth/register", json=body, headers={"X-CSRFToken": token}).status_code == 201


def test_security_headers(client):
    headers = client.get("/login").headers
    assert headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in headers["Content-Security-Policy"]
