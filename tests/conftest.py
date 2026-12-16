import pytest

from api.graph.scenarios import SAMPLE_DIR


@pytest.fixture(scope="session", autouse=True)
def sample_docs_exist():
    """Scenarios read db/sample_docs; generate them (dated today) if a fresh checkout lacks them."""
    if not (SAMPLE_DIR / "injected_bill.pdf").exists():
        from db.sample_docs import generate
        generate()
