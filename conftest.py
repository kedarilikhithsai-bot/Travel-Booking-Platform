"""Shared pytest fixtures for isolated local-mode API testing."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app
from app.aws_clients import LocalStore


@pytest.fixture(autouse=True)
def _disable_disk_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISABLE_LOCAL_PERSISTENCE", "1")


@pytest.fixture()
def local_store() -> LocalStore:
    return LocalStore(data_file=None, seed=True)


@pytest.fixture()
def app(local_store: LocalStore):
    flask_app = create_app(
        config_override={
            "TESTING": True,
            "STORAGE_BACKEND": "local",
            "APP_ENV": "development",
            "JWT_SECRET_KEY": "test-secret-key-with-at-least-32-characters-001",
            "LOCAL_STORE_INSTANCE": local_store,
        }
    )
    return flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def register_and_get_headers(
    client,
    full_name: str = "Alex Morgan",
    email: str = "alex@example.com",
    password: str = "StrongPass123!",
) -> tuple[dict[str, str], dict]:
    resp = client.post(
        "/api/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert resp.status_code == 201, resp.get_json()
    payload = resp.get_json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    return headers, payload["user"]
