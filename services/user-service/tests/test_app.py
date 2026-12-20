import pytest

from app import create_app, db


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "UP"


def test_ready(client):
    assert client.get("/ready").status_code == 200


def test_create_and_get_user(client):
    res = client.post("/api/users", json={"name": "Zurriat", "email": "Z@Example.com"})
    assert res.status_code == 201
    user = res.get_json()
    assert user["email"] == "z@example.com"
    res = client.get(f"/api/users/{user['id']}")
    assert res.status_code == 200
    assert res.get_json()["name"] == "Zurriat"


def test_list_users(client):
    client.post("/api/users", json={"name": "A", "email": "a@x.com"})
    client.post("/api/users", json={"name": "B", "email": "b@x.com"})
    assert len(client.get("/api/users").get_json()) == 2


def test_duplicate_email_rejected(client):
    client.post("/api/users", json={"name": "A", "email": "a@x.com"})
    res = client.post("/api/users", json={"name": "A2", "email": "a@x.com"})
    assert res.status_code == 409


@pytest.mark.parametrize("payload", [{}, {"name": "A"}, {"name": "A", "email": "bad"}])
def test_invalid_user_rejected(client, payload):
    assert client.post("/api/users", json=payload).status_code == 400


def test_missing_user_404(client):
    assert client.get("/api/users/999").status_code == 404


def test_delete_user(client):
    uid = client.post("/api/users", json={"name": "A", "email": "a@x.com"}).get_json()["id"]
    assert client.delete(f"/api/users/{uid}").status_code == 204
    assert client.get(f"/api/users/{uid}").status_code == 404


def test_metrics_endpoint(client):
    client.get("/health")
    res = client.get("/metrics")
    assert res.status_code == 200
    assert b"flask_http_request" in res.data
