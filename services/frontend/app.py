"""Frontend - web UI and API gateway for the FYP ShopLite microservices application."""
import os

import requests
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from prometheus_client import CollectorRegistry
from prometheus_flask_exporter import PrometheusMetrics

SERVICE_NAME = "frontend"
APP_VERSION = os.getenv("APP_VERSION", "v1")
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:5001")
PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://product-service:5002")
ORDER_SERVICE_URL = os.getenv("ORDER_SERVICE_URL", "http://order-service:5003")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "10"))


def call(method, url, **kwargs):
    """Call a backend service; returns (json_or_None, status_code, error_message)."""
    try:
        res = requests.request(method, url, timeout=HTTP_TIMEOUT, **kwargs)
        try:
            body = res.json()
        except ValueError:
            body = None
        error = body.get("error") if isinstance(body, dict) and res.status_code >= 400 else None
        return body, res.status_code, error
    except requests.RequestException as exc:
        return None, 503, f"Service unavailable: {exc.__class__.__name__}"


def create_app(config=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "fyp-dev-secret")
    if config:
        app.config.update(config)

    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="endpoint")
    metrics.info("app_info", "Application info", service=SERVICE_NAME, version=APP_VERSION)

    @app.context_processor
    def inject_globals():
        return {"app_version": APP_VERSION}

    @app.get("/health")
    def health():
        return jsonify(status="UP", service=SERVICE_NAME, version=APP_VERSION)

    @app.get("/api/status")
    def status():
        """Aggregated health of all backend services."""
        result = {}
        for name, url in (("user-service", USER_SERVICE_URL),
                          ("product-service", PRODUCT_SERVICE_URL),
                          ("order-service", ORDER_SERVICE_URL)):
            _, code, _ = call("GET", f"{url}/health")
            result[name] = "UP" if code == 200 else "DOWN"
        overall = 200 if all(v == "UP" for v in result.values()) else 503
        return jsonify(frontend="UP", services=result), overall

    @app.get("/")
    def index():
        products, _, error = call("GET", f"{PRODUCT_SERVICE_URL}/api/products")
        return render_template("index.html", products=products or [], error=error)

    @app.get("/search")
    def search():
        q = request.args.get("q", "")
        data, _, error = call("GET", f"{PRODUCT_SERVICE_URL}/api/products/search", params={"q": q})
        results = (data or {}).get("results", [])
        return render_template("search.html", q=q, results=results, error=error)

    @app.get("/users")
    def users():
        users_list, _, error = call("GET", f"{USER_SERVICE_URL}/api/users")
        return render_template("users.html", users=users_list or [], error=error)

    @app.post("/users")
    def create_user():
        payload = {"name": request.form.get("name", ""), "email": request.form.get("email", "")}
        body, code, error = call("POST", f"{USER_SERVICE_URL}/api/users", json=payload)
        if code == 201:
            flash(f"User '{body['name']}' created with ID {body['id']}", "success")
        else:
            flash(f"Could not create user: {error}", "danger")
        return redirect(url_for("users"))

    @app.get("/orders")
    def orders():
        orders_list, _, error = call("GET", f"{ORDER_SERVICE_URL}/api/orders")
        users_list, _, _ = call("GET", f"{USER_SERVICE_URL}/api/users")
        products, _, _ = call("GET", f"{PRODUCT_SERVICE_URL}/api/products")
        return render_template("orders.html", orders=orders_list or [], users=users_list or [],
                               products=products or [], error=error)

    @app.post("/orders")
    def create_order():
        payload = {
            "user_id": request.form.get("user_id"),
            "product_id": request.form.get("product_id"),
            "quantity": request.form.get("quantity", 1),
        }
        body, code, error = call("POST", f"{ORDER_SERVICE_URL}/api/orders", json=payload)
        if code == 201:
            flash(f"Order #{body['id']} placed: {body['quantity']} x {body['product_name']} "
                  f"(total ${body['total']:.2f})", "success")
        else:
            flash(f"Order failed: {error}", "danger")
        return redirect(url_for("orders"))

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
