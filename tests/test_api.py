import time

from fastapi.testclient import TestClient

from app.api import _rate_buckets, app
from app.config import RATE_LIMIT_PER_MIN

client = TestClient(app)


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "model" in body


def test_samples_endpoint_lists_files():
    resp = client.get("/api/samples")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] >= 1
    assert isinstance(body["samples"], list)


def test_path_traversal_blocked():
    resp = client.get("/api/samples/..%2F.env")
    assert resp.status_code in (400, 404)


def test_invalid_upload_rejected():
    _rate_buckets.clear()
    resp = client.post(
        "/api/extract",
        files={"file": ("not_an_image.txt", b"hello world", "text/plain")},
    )
    assert resp.status_code == 400


def test_rate_limit_blocks_excess_requests():
    _rate_buckets.clear()
    test_ip = "203.0.113.99"
    _rate_buckets[test_ip] = [time.monotonic()] * RATE_LIMIT_PER_MIN
    resp = client.post(
        "/api/extract-sample/X00016469612.jpg",
        headers={"x-forwarded-for": test_ip},
    )
    assert resp.status_code == 429
    _rate_buckets.clear()


def test_eval_endpoint():
    resp = client.get("/api/eval")
    assert resp.status_code == 200
    assert "available" in resp.json()
