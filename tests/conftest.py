import pytest

from app.database import db


@pytest.fixture(autouse=True, scope="session")
def _init_database():
    """Ensure DB tables exist so tests don't depend on execution order."""
    db.init_db()
