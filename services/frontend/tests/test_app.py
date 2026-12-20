from unittest.mock import MagicMock, patch

import pytest
import requests

from app import create_app


def fake_response(status, payload):
    res = MagicMock()
    res.status_code = status
    res.json.return_value = payload
    return res


@pytest.fixture
def client():
    app = create_app({"TESTING": True})
    with app.test_client() as client:
        yield client


def test_health(client):
    assert client.get("/health").get_json()["service"] == "frontend"


@patch("app.requests.request")
def test_index_lists_products(mock_req, client):
    mock_req.return_value = fake_response(200, [{"id": 1, "name": "Laptop", "price": 1200.0, "stock": 5}])
    res = client.get("/")
    assert res.status_code == 200
    assert b"Laptop" in res.data
    assert b"Product Catalogue" in res.data


@patch("app.requests.request", side_effect=requests.ConnectionError("down"))
def test_index_handles_backend_down(_mock, client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"Service unavailable" in res.data


@patch("app.requests.request")
def test_search(mock_req, client):
    mock_req.return_value = fake_response(200, {"query": "mo", "results": [
        {"id": 5, "name": "Monitor", "price": 300.0, "stock": 1}]})
    res = client.get("/search?q=mo")
    assert b"Monitor" in res.data
    assert b"1 result(s)" in res.data


@patch("app.requests.request")
def test_create_user_flashes_success(mock_req, client):
    mock_req.side_effect = [
        fake_response(201, {"id": 7, "name": "Ali", "email": "ali@x.com"}),  # POST user
        fake_response(200, [{"id": 7, "name": "Ali", "email": "ali@x.com"}]),  # GET users
    ]
    res = client.post("/users", data={"name": "Ali", "email": "ali@x.com"}, follow_redirects=True)
    assert b"created with ID 7" in res.data


@patch("app.requests.request")
def test_create_order_failure_flash(mock_req, client):
    mock_req.side_effect = [
        fake_response(409, {"error": "Insufficient stock"}),  # POST order
        fake_response(200, []), fake_response(200, []), fake_response(200, []),  # orders page
    ]
    res = client.post("/orders", data={"user_id": 1, "product_id": 1, "quantity": 999},
                      follow_redirects=True)
    assert b"Order failed: Insufficient stock" in res.data


@patch("app.requests.request")
def test_status_aggregates_services(mock_req, client):
    mock_req.return_value = fake_response(200, {"status": "UP"})
    res = client.get("/api/status")
    assert res.status_code == 200
    assert res.get_json()["services"]["order-service"] == "UP"


def test_version_badge_rendered(client):
    with patch("app.requests.request", return_value=fake_response(200, [])):
        res = client.get("/")
    assert b'id="app-version"' in res.data
    assert b"<title>ShopLite - " in res.data
