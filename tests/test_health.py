"""M0 acceptance: the API process boots and answers /api/py/health."""
from fastapi.testclient import TestClient

from api.index import app


def test_health():
    r = TestClient(app).get("/api/py/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
