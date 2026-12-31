import os
os.environ["DB_PROVIDER"] = "sqlite"
os.environ["SUPABASE_DB_URL"] = ""
os.environ["ALLOW_TEST_AUTH"] = "true"

import pytest

from app.database import db


@pytest.fixture(autouse=True, scope="session")
def _init_database():
    """Ensure DB tables exist so tests don't depend on execution order."""
    from app.config import settings
    assert settings.db_provider.lower() == "sqlite", "Tests must never run against Supabase"
    db.init_db()
