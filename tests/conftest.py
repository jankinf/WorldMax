"""Shared fixtures for offline tests."""
import pytest

from worldmax.core.config import Settings


@pytest.fixture
def settings():
    return Settings(video_backend="api")
