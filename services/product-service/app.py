"""Product Service - product catalogue and stock management (FYP DevSecOps microservices demo)."""
import hashlib
import os
import time

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_client import CollectorRegistry
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import text

db = SQLAlchemy()
SERVICE_NAME = "product-service"
APP_VERSION = os.getenv("APP_VERSION", "v1")
# Amount of CPU work done per search request (used to demonstrate HPA scaling)
SEARCH_WORK = int(os.getenv("SEARCH_WORK", "20000"))

SEED_PRODUCTS = [
    ("Laptop", 1200.0, 50),
    ("Smartphone", 800.0, 100),
    ("Headphones", 150.0, 200),
    ("Keyboard", 60.0, 150),
    ("Monitor", 300.0, 80),
    ("Mouse", 25.0, 300),
]


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "price": self.price, "stock": self.stock}


def init_db(app, retries=30, delay=2):
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
                if Product.query.count() == 0:
                    for name, price, stock in SEED_PRODUCTS:
                        db.session.add(Product(name=name, price=price, stock=stock))
                    db.session.commit()
            return
        except Exception as exc:  # pragma: no cover
            with app.app_context():
                db.session.rollback()
            app.logger.warning("DB not ready (attempt %s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Database not reachable")


def relevance_score(query, name, rounds):
    """Deliberately CPU-intensive scoring function (simulates a ranking algorithm)."""
    digest = f"{query}:{name}".encode()
    for _ in range(rounds):
        digest = hashlib.sha256(digest).digest()
    bonus = 1000 if query.lower() in name.lower() else 0
    return bonus + digest[0]


def create_app(config=None):
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///products.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    if config:
        app.config.update(config)

    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="endpoint")
    metrics.info("app_info", "Application info", service=SERVICE_NAME, version=APP_VERSION)

    db.init_app(app)
    init_db(app)

    @app.get("/health")
    def health():
        return jsonify(status="UP", service=SERVICE_NAME, version=APP_VERSION)

    @app.get("/ready")
    def ready():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="READY")
        except Exception as exc:
            return jsonify(status="NOT_READY", error=str(exc)), 503

    @app.get("/api/products")
    def list_products():
        return jsonify([p.to_dict() for p in Product.query.order_by(Product.id).all()])

    @app.get("/api/products/<int:product_id>")
    def get_product(product_id):
        product = db.session.get(Product, product_id)
        if product is None:
            return jsonify(error="Product not found"), 404
        return jsonify(product.to_dict())

    @app.post("/api/products")
    def create_product():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        try:
            price = float(data.get("price"))
            stock = int(data.get("stock", 0))
        except (TypeError, ValueError):
            return jsonify(error="'price' and 'stock' must be numeric"), 400
        if not name or price <= 0 or stock < 0:
            return jsonify(error="Invalid product data"), 400
        if Product.query.filter_by(name=name).first():
            return jsonify(error="Product already exists"), 409
        product = Product(name=name, price=price, stock=stock)
        db.session.add(product)
        db.session.commit()
        return jsonify(product.to_dict()), 201

    @app.post("/api/products/<int:product_id>/reserve")
    def reserve_stock(product_id):
        """Called by order-service to decrement stock when an order is placed."""
        data = request.get_json(silent=True) or {}
        try:
            quantity = int(data.get("quantity", 1))
        except (TypeError, ValueError):
            return jsonify(error="'quantity' must be an integer"), 400
        if quantity <= 0:
            return jsonify(error="'quantity' must be positive"), 400
        product = db.session.get(Product, product_id, with_for_update=True)
        if product is None:
            return jsonify(error="Product not found"), 404
        if product.stock < quantity:
            return jsonify(error="Insufficient stock", available=product.stock), 409
        product.stock -= quantity
        db.session.commit()
        return jsonify(product.to_dict())

    @app.get("/api/products/search")
    def search_products():
        query = (request.args.get("q") or "").strip()
        products = Product.query.all()
        ranked = sorted(
            products,
            key=lambda p: relevance_score(query, p.name, SEARCH_WORK // max(len(products), 1)),
            reverse=True,
        )
        matches = [p.to_dict() for p in ranked if query.lower() in p.name.lower()]
        return jsonify(query=query, results=matches)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5002")))
