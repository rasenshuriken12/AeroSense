"""Shared pytest fixtures: the app runs against the project's real artifacts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client() -> TestClient:
    from main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def store():
    from services.datastore import get_store
    return get_store()
