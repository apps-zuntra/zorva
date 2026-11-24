"""Tests for isolated browser profiles per meeting account."""
from pathlib import Path
from app.meet.browser import get_profile_dir
from app.config import settings


def test_default_profile_dir():
    p = get_profile_dir(None)
    assert p.resolve() == settings.browser_profile_dir.resolve()
    assert p.exists()


def test_per_account_profile_dir():
    account_id = "test_acc_99"
    p = get_profile_dir(account_id)
    expected = (settings.resolved_data_dir / "browser_profiles" / account_id).resolve()
    assert p == expected
    assert p.exists()
