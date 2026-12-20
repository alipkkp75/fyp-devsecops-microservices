"""User Service - manages customer accounts (FYP DevSecOps microservices demo)."""
import os
import time

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_client import CollectorRegistry
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import text

db = SQLAlchemy()
SERVICE_NAME = "user-service"
APP_VERSION = os.getenv("APP_VERSION", "v1")


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "email": self.email}


def init_db(app, retries=30, delay=2):
    """Create tables, retrying while the database server is still starting."""
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
            return
        except Exception as exc:  # pragma: no cover - only hit when DB is down
            app.logger.warning("DB not ready (attempt %s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Database not reachable")


def create_app(config=None):
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///users.db")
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

    @app.get("/api/users")
    def list_users():
        return jsonify([u.to_dict() for u in User.query.order_by(User.id).all()])

    @app.get("/api/users/<int:user_id>")
    def get_user(user_id):
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify(error="User not found"), 404
        return jsonify(user.to_dict())

    @app.post("/api/users")
    def create_user():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        email = (data.get("email") or "").strip().lower()
        if not name or not email or "@" not in email:
            return jsonify(error="Valid 'name' and 'email' are required"), 400
        if User.query.filter_by(email=email).first():
            return jsonify(error="Email already registered"), 409
        user = User(name=name, email=email)
        db.session.add(user)
        db.session.commit()
        return jsonify(user.to_dict()), 201

    @app.delete("/api/users/<int:user_id>")
    def delete_user(user_id):
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify(error="User not found"), 404
        db.session.delete(user)
        db.session.commit()
        return "", 204

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5001")))
