"""Tests for User and MeetingAccount database operations and SQLite safe schema inspection."""
import pytest
from pathlib import Path
from app.database import db, MeetingPlatform
from app.database.models import MeetingAccountUpdate


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    """Provide an isolated test database for each test run."""
    db_file = tmp_path / "test_accounts.db"
    db.db_path = db_file
    db.init_db()
    yield


def test_default_user_and_account_created_on_init():
    user = db.get_or_create_default_user()
    assert user is not None
    assert user.id == "default_user"
    assert user.email == "user@local.app"

    account = db.get_default_meeting_account(user.id)
    assert account is not None
    assert account.is_default is True
    assert account.platform == MeetingPlatform.GOOGLE_MEET


def test_create_and_list_multiple_meeting_accounts():
    user = db.get_or_create_default_user()

    acc1 = db.create_meeting_account(
        user_id=user.id,
        email="work@company.com",
        display_name="Work Bot",
        platform=MeetingPlatform.GOOGLE_MEET,
        is_default=False,
    )
    assert acc1.id is not None
    assert acc1.email == "work@company.com"
    assert acc1.session_profile_path is not None

    accounts = db.list_meeting_accounts(user.id)
    assert len(accounts) >= 2


def test_set_default_meeting_account():
    user = db.get_or_create_default_user()

    acc2 = db.create_meeting_account(
        user_id=user.id,
        email="personal@gmail.com",
        display_name="Personal Bot",
        platform=MeetingPlatform.GOOGLE_MEET,
        is_default=False,
    )

    # Set acc2 as default
    updated = db.set_default_meeting_account(user.id, acc2.id)
    assert updated.is_default is True

    # Verify default switched
    default_acc = db.get_default_meeting_account(user.id)
    assert default_acc.id == acc2.id


def test_delete_meeting_account():
    user = db.get_or_create_default_user()

    acc = db.create_meeting_account(
        user_id=user.id,
        email="to_delete@gmail.com",
        display_name="Temporary Bot",
        platform=MeetingPlatform.GOOGLE_MEET,
    )
    assert db.get_meeting_account(acc.id) is not None

    success = db.delete_meeting_account(acc.id)
    assert success is True
    assert db.get_meeting_account(acc.id) is None


def test_safe_schema_migration_idempotent():
    """Verify init_db schema inspection runs safely without SQLite ALTER TABLE errors."""
    # Running init_db multiple times must not raise 'duplicate column name' or syntax errors
    db.init_db()
    db.init_db()
    db.init_db()
    user = db.get_or_create_default_user()
    assert user is not None
