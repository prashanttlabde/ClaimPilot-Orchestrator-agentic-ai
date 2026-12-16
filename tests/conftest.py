import pytest

from api.graph.scenarios import SAMPLE_DIR


@pytest.fixture(scope="session", autouse=True)
def sample_docs_exist():
    """Scenarios read db/sample_docs; generate them (dated today) if a fresh checkout lacks them."""
    if not (SAMPLE_DIR / "injected_bill.pdf").exists():
        from db.sample_docs import generate
        generate()


@pytest.fixture(autouse=True)
def memory_limiter(monkeypatch):
    """Fresh in-memory limiter per test (no database); the run limit is generous unless a test lowers it."""
    from api.index import app, get_limiter
    from api.ratelimit import MemoryLimiter
    lim = MemoryLimiter()
    app.dependency_overrides[get_limiter] = lambda: lim
    monkeypatch.setenv("RUNS_PER_HOUR", "1000")
    yield lim
    app.dependency_overrides.pop(get_limiter, None)
