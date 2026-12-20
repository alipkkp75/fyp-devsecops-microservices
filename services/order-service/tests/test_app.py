from unittest.mock import MagicMock, patch

import pytest
import requests

from app import create_app, db


def fake_response(status, payload=None):
    res = MagicMock()
    res.status_code = status
    res.json.return_value = payload or {}
    if status >= 400:
        res.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status}")
    return res


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


def test_health(client):
    assert client.get("/health").get_json()["service"] == "order-service"


@patch("app.requests.post")
@patch("app.requests.get")
def test_create_order_success(mock_get, mock_post, client):
    mock_get.return_value = fake_response(200, {"id": 1, "name": "A"})
    mock_post.return_value = fake_response(200, {"id": 2, "name": "Mouse", "price": 25.0, "stock": 10})
    res = client.post("/api/orders", json={"user_id": 1, "product_id": 2, "quantity": 3})
    assert res.status_code == 201
    order = res.get_json()
    assert order["total"] == 75.0
    assert order["product_name"] == "Mouse"
    # verify the inter-service calls
    assert "/api/users/1" in mock_get.call_args[0][0]
    assert "/api/products/2/reserve" in mock_post.call_args[0][0]
    assert mock_post.call_args[1]["json"] == {"quantity": 3}


@patch("app.requests.get")
def test_order_unknown_user(mock_get, client):
    mock_get.return_value = fake_response(404)
    res = client.post("/api/orders", json={"user_id": 9, "product_id": 1})
    assert res.status_code == 404


@patch("app.requests.post")
@patch("app.requests.get")
def test_order_insufficient_stock(mock_get, mock_post, client):
    mock_get.return_value = fake_response(200, {"id": 1})
    mock_post.return_value = fake_response(409, {"error": "Insufficient stock"})
    res = client.post("/api/orders", json={"user_id": 1, "product_id": 1, "quantity": 999})
    assert res.status_code == 409
    assert res.get_json()["error"] == "Insufficient stock"


@patch("app.requests.get", side_effect=requests.ConnectionError("down"))
def test_order_dependency_down(_mock_get, client):
    res = client.post("/api/orders", json={"user_id": 1, "product_id": 1})
    assert res.status_code == 503


@pytest.mark.parametrize("payload", [{}, {"user_id": "x", "product_id": 1}, {"user_id": 1, "product_id": 1, "quantity": 0}])
def test_invalid_order(client, payload):
    assert client.post("/api/orders", json=payload).status_code == 400


@patch("app.requests.post")
@patch("app.requests.get")
def test_list_and_filter_orders(mock_get, mock_post, client):
    mock_get.return_value = fake_response(200, {"id": 1})
    mock_post.return_value = fake_response(200, {"id": 1, "name": "Laptop", "price": 100.0})
    client.post("/api/orders", json={"user_id": 1, "product_id": 1})
    client.post("/api/orders", json={"user_id": 2, "product_id": 1})
    assert len(client.get("/api/orders").get_json()) == 2
    assert len(client.get("/api/orders?user_id=2").get_json()) == 1
    assert client.get("/api/orders/1").status_code == 200
    assert client.get("/api/orders/99").status_code == 404
