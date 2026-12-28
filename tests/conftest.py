"""Shared by all tests."""

import pytest


@pytest.fixture(autouse=True)
def no_page_copies(monkeypatch):
    """Copies would mix answers of different tests and land in the user's own folder."""
    monkeypatch.setenv("EYE_CACHE", "0")
