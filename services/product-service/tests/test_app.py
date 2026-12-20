import pytest

from app import create_app, db, relevance_score


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


def test_health(client):
    assert client.get("/health").get_json()["status"] == "UP"


def test_seed_products_loaded(client):
    products = client.get("/api/products").get_json()
    assert len(products) == 6
    assert products[0]["name"] == "Laptop"


def test_get_product(client):
    res = client.get("/api/products/1")
    assert res.status_code == 200
    assert res.get_json()["price"] == 1200.0


def test_get_missing_product(client):
    assert client.get("/api/products/999").status_code == 404


def test_create_product(client):
    res = client.post("/api/products", json={"name": "Webcam", "price": 45.5, "stock": 10})
    assert res.status_code == 201
    assert res.get_json()["name"] == "Webcam"


@pytest.mark.parametrize(
    "payload",
    [{"name": "X", "price": "abc"}, {"name": "", "price": 10}, {"name": "X", "price": -1}],
)
def test_invalid_product_rejected(client, payload):
    assert client.post("/api/products", json=payload).status_code == 400


def test_reserve_stock_decrements(client):
    res = client.post("/api/products/1/reserve", json={"quantity": 5})
    assert res.status_code == 200
    assert res.get_json()["stock"] == 45


def test_reserve_insufficient_stock(client):
    res = client.post("/api/products/1/reserve", json={"quantity": 10_000})
    assert res.status_code == 409


def test_reserve_invalid_quantity(client):
    assert client.post("/api/products/1/reserve", json={"quantity": 0}).status_code == 400


def test_search(client):
    data = client.get("/api/products/search?q=mo").get_json()
    names = {p["name"] for p in data["results"]}
    assert names == {"Monitor", "Mouse"}


def test_relevance_score_prefers_match():
    assert relevance_score("lap", "Laptop", 10) > relevance_score("lap", "Mouse", 10)
