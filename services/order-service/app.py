"""Order Service - places orders by calling user-service and product-service (FYP DevSecOps demo)."""
import os
import time
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_client import CollectorRegistry, Counter
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import text

db = SQLAlchemy()
SERVICE_NAME = "order-service"
APP_VERSION = os.getenv("APP_VERSION", "v1")
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:5001")
PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://product-service:5002")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    product_id = db.Column(db.Integer, nullable=False)
    product_name = db.Column(db.String(100), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "product_id": self.product_id,
            "product_name": self.product_name,
            "quantity": self.quantity,
            "total": round(self.total, 2),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def init_db(app, retries=30, delay=2):
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
            return
        except Exception as exc:  # pragma: no cover
            app.logger.warning("DB not ready (attempt %s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Database not reachable")


def create_app(config=None):
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///orders.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    if config:
        app.config.update(config)

    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="endpoint")
    metrics.info("app_info", "Application info", service=SERVICE_NAME, version=APP_VERSION)
    orders_counter = Counter(
        "orders_placed_total", "Number of orders placed", ["result"],
        registry=registry or metrics.registry,
    )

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

    @app.get("/api/orders")
    def list_orders():
        query = Order.query.order_by(Order.id.desc())
        user_id = request.args.get("user_id", type=int)
        if user_id:
            query = query.filter_by(user_id=user_id)
        return jsonify([o.to_dict() for o in query.all()])

    @app.get("/api/orders/<int:order_id>")
    def get_order(order_id):
        order = db.session.get(Order, order_id)
        if order is None:
            return jsonify(error="Order not found"), 404
        return jsonify(order.to_dict())

    @app.post("/api/orders")
    def create_order():
        data = request.get_json(silent=True) or {}
        try:
            user_id = int(data.get("user_id"))
            product_id = int(data.get("product_id"))
            quantity = int(data.get("quantity", 1))
        except (TypeError, ValueError):
            orders_counter.labels("invalid").inc()
            return jsonify(error="'user_id', 'product_id' and 'quantity' must be integers"), 400
        if quantity <= 0:
            orders_counter.labels("invalid").inc()
            return jsonify(error="'quantity' must be positive"), 400

        try:
            # 1. Validate the user exists (inter-service call to user-service)
            user_res = requests.get(f"{USER_SERVICE_URL}/api/users/{user_id}", timeout=HTTP_TIMEOUT)
            if user_res.status_code == 404:
                orders_counter.labels("rejected").inc()
                return jsonify(error="User not found"), 404
            user_res.raise_for_status()

            # 2. Reserve stock (inter-service call to product-service)
            stock_res = requests.post(
                f"{PRODUCT_SERVICE_URL}/api/products/{product_id}/reserve",
                json={"quantity": quantity},
                timeout=HTTP_TIMEOUT,
            )
            if stock_res.status_code in (404, 409):
                orders_counter.labels("rejected").inc()
                return jsonify(error=stock_res.json().get("error", "Cannot reserve stock")), stock_res.status_code
            stock_res.raise_for_status()
            product = stock_res.json()
        except requests.RequestException as exc:
            orders_counter.labels("error").inc()
            return jsonify(error=f"Dependent service unavailable: {exc}"), 503

        order = Order(
            user_id=user_id,
            product_id=product_id,
            product_name=product["name"],
            quantity=quantity,
            total=product["price"] * quantity,
        )
        db.session.add(order)
        db.session.commit()
        orders_counter.labels("success").inc()
        return jsonify(order.to_dict()), 201

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5003")))
