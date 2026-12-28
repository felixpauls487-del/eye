"""Shared by all tests."""

import pytest


@pytest.fixture(autouse=True)
def no_page_copies(monkeypatch, tmp_path_factory):
    """Copies would mix answers of different tests and land in the user's own folder.

    The folder also holds what a person has agreed to, which must not change a test.
    """
    monkeypatch.setenv("EYE_CACHE", "0")
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path_factory.mktemp("state")))
