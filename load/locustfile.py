"""Locust workload for ShopLite.

Usage examples (run from the EC2 host):
  # constant workload (normal / high)
  locust -f locustfile.py --headless -H http://$(minikube ip):30080 -u 10  -r 2  -t 3m --csv results/normal
  locust -f locustfile.py --headless -H http://$(minikube ip):30080 -u 80  -r 10 -t 3m --csv results/high
  # gradually increasing workload for the HPA demonstration (step shape)
  LOAD_SHAPE=step locust -f locustfile.py --headless -H http://$(minikube ip):30080 --csv results/step
"""
import os
import random
import uuid

from locust import HttpUser, LoadTestShape, between, task

SEARCH_TERMS = ["lap", "mo", "key", "phone", "head", "o"]


class ShopUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        res = self.client.post("/users", data={"name": "Load User",
                                               "email": f"load-{uuid.uuid4().hex[:10]}@test.com"},
                               name="POST /users")

    @task(5)
    def search(self):
        self.client.get(f"/search?q={random.choice(SEARCH_TERMS)}", name="GET /search")

    @task(3)
    def browse_catalogue(self):
        self.client.get("/", name="GET /")

    @task(1)
    def view_orders(self):
        self.client.get("/orders", name="GET /orders")

    @task(1)
    def place_order(self):
        self.client.post("/orders", data={"user_id": random.randint(1, 5),
                                          "product_id": random.randint(1, 6), "quantity": 1},
                         name="POST /orders")


if os.getenv("LOAD_SHAPE") == "step":
    class StepLoadShape(LoadTestShape):
        """Gradually increase users: 10 -> 20 -> 40 -> 60 -> 80, then ramp down to observe scale-in."""
        stages = [
            (90, 10, 5), (180, 20, 5), (270, 40, 10), (360, 60, 10), (480, 80, 10), (600, 5, 10),
        ]

        def tick(self):
            run_time = self.get_run_time()
            for end, users, rate in self.stages:
                if run_time < end:
                    return users, rate
            return None
