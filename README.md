# ShopLite – Automated, Scalable & Resilient Microservices Deployment and Monitoring

**FYP – DevSecOps Lab** · Syed Zurriat Hussain (FA23-BCT-041)

ShopLite is a small e-commerce application made of four Python/Flask microservices and a PostgreSQL
database, delivered by a Jenkins CI/CD pipeline to a Minikube Kubernetes cluster on AWS EC2 and
monitored with Prometheus & Grafana.

```
            ┌──────────────┐  NodePort 30080
 Browser ──▶│   frontend   │─────────────────────────────┐
            └──────┬───────┘                             │
          REST     │          REST                       │ REST
     ┌─────────────┼───────────────────┐                 │
     ▼             ▼                   ▼                 │
┌───────────┐ ┌───────────────┐ ┌───────────────┐        │
│user-svc   │ │product-svc    │◀│order-svc      │◀───────┘
│:5001      │ │:5002 (HPA)    │ │:5003          │──▶ user-svc (validate user)
└────┬──────┘ └──────┬────────┘ └──────┬────────┘
     └───────────────┼─────────────────┘
                     ▼
              ┌──────────────┐   PV/PVC (hostPath /data/fyp-postgres)
              │ PostgreSQL 16│
              └──────────────┘
```

| Service | Port | Responsibility |
|---|---|---|
| `frontend` | 5000 | Web UI + API gateway; aggregates the other services |
| `user-service` | 5001 | Customer accounts (CRUD) |
| `product-service` | 5002 | Catalogue, stock reservation, CPU-intensive search (HPA target) |
| `order-service` | 5003 | Places orders: validates user ➜ reserves stock ➜ stores order |
| `postgres` | 5432 | Persistent storage for all services |

Every service exposes `/health`, `/ready` (DB) and Prometheus `/metrics`.

## Repository layout
| Path | Content |
|---|---|
| `services/*` | Source, unit tests (pytest) and Dockerfile of each microservice |
| `tests/functional` | Selenium WebDriver end-to-end tests (pytest-html report, screenshots on failure) |
| `docker-compose.yml` | Stack used by the functional-test stage (incl. Selenium standalone Chrome) |
| `k8s/` | Namespace, Secret, PV/PVC, Deployments, Services, HPA |
| `monitoring/` | kube-prometheus-stack values, ServiceMonitor, alert rules, Grafana dashboard |
| `load/` | Locust workload (`locustfile.py`) and HPA load generator |
| `scripts/` | EC2 provisioning, fault-tolerance, rolling-update and scaling-watch scripts |
| `Jenkinsfile` | Declarative CI/CD pipeline |

## Pipeline stages
1. **Code Fetch** – checkout from GitHub (webhook trigger), prints repo/branch/commit/status
2. **Code Build** – each service built in parallel inside a `python:3.12-slim` Docker agent
3. **Unit Testing** – pytest + coverage, JUnit results published in Jenkins
4. **Docker Image Creation** – build, tag (`<build#>` and `latest`) and push to DockerHub
5. **Functional Testing** – docker compose stack + Selenium, HTML report and failure screenshots
6. **Kubernetes Deployment** – rendered manifests applied to Minikube, rollout status checked
7. **Verify Deployment** – end-to-end health check via NodePort
8. **Monitoring** – Prometheus & Grafana via Helm, ServiceMonitor + dashboard
9. **Cleanup** – configurable delay, then removal of all K8s, monitoring and Docker resources

## Local quick start
```bash
for s in user-service product-service order-service frontend; do docker build -t fyp/fyp-$s services/$s; done
docker compose up -d && open http://localhost:8081
```
