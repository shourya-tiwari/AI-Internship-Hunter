"""API load test (M11, docs/DEPLOYMENT.md).

    pip install locust
    OWNER_TOKEN=... SERVICE_TOKEN=... locust -f infra/loadtest/locustfile.py \
        --host http://localhost:8000 --users 20 --spawn-rate 4 --run-time 3m

Exercises the read-heavy dashboard/timeline paths and the n8n-style stage triggers
(with an Idempotency-Key so a retried request is a no-op). Watch p95 latency and
the error rate; the API target for the single-container deploy is p95 < 400ms for
reads at 20 concurrent users.
"""

from __future__ import annotations

import os
import uuid

from locust import HttpUser, between, task

_OWNER = {"Authorization": f"Bearer {os.environ.get('OWNER_TOKEN', 'dev-owner-token')}"}
_SERVICE = {"Authorization": f"Bearer {os.environ.get('SERVICE_TOKEN', 'dev-service-token')}"}


class Operator(HttpUser):
    wait_time = between(0.5, 2.0)

    @task(5)
    def dashboard(self) -> None:
        self.client.get("/api/v1/dashboard/summary", headers=_OWNER, name="dashboard/summary")

    @task(4)
    def timeline(self) -> None:
        self.client.get(
            "/api/v1/analytics/timeline?limit=50", headers=_OWNER, name="analytics/timeline"
        )

    @task(3)
    def funnel(self) -> None:
        self.client.get("/api/v1/analytics/funnel", headers=_OWNER, name="analytics/funnel")

    @task(2)
    def queue(self) -> None:
        self.client.get("/api/v1/email-queue?page_size=25", headers=_OWNER, name="email-queue")

    @task(1)
    def metrics(self) -> None:
        self.client.get("/api/v1/metrics", headers=_OWNER, name="metrics")


class N8nOrchestrator(HttpUser):
    wait_time = between(5, 15)

    @task
    def trigger_reply_scan(self) -> None:
        self.client.post(
            "/api/v1/pipeline/stages/reply-scan:run",
            json={"correlation_id": str(uuid.uuid4())},
            headers={**_SERVICE, "Idempotency-Key": str(uuid.uuid4())},
            name="stages/reply-scan:run",
        )
