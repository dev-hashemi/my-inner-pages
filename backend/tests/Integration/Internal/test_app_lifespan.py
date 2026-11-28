from unittest.mock import AsyncMock, MagicMock, Mock, call

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import AsyncClient

from app.core.config import Settings
from app.core.deps import database
from app.core.deps.database import get_client
from app.main import create_app


def test_health_after_restarting_app(test_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """Starting the same ASGI app twice must reconnect on the new event loop."""
    monkeypatch.setattr("app.main.get_settings", lambda: test_settings)
    app = create_app()
    # Keep a failed startup from sleeping through the production retry schedule.
    monkeypatch.setattr(database, "sleep", AsyncMock())
    for _ in range(2):
        with TestClient(app) as client:
            response = client.get("/health")
            assert response.status_code == 200
            assert response.json()["database"] == "connected"


@pytest.mark.asyncio
async def test_health_reports_injected_database_failure(app: FastAPI, client: AsyncClient) -> None:
    database = Mock()
    database.admin.command = AsyncMock(side_effect=ConnectionError("unavailable"))
    app.dependency_overrides[get_client] = lambda: database

    response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy", "database": "disconnected", "error": "unavailable"
    }
    database.admin.command.assert_awaited_once_with("ping")


@pytest.mark.asyncio
async def test_failed_startup_closes_client_and_reports_error(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock()
    failure = ConnectionError("database unavailable")
    initialize = AsyncMock(side_effect=failure)
    sleep = AsyncMock()
    report = Mock()
    monkeypatch.setattr(database, "AsyncIOMotorClient", lambda url: client)
    monkeypatch.setattr(database, "init_database", initialize)
    monkeypatch.setattr(database, "sleep", sleep)
    monkeypatch.setattr(database, "capture_exception", report)

    with pytest.raises(ConnectionError, match="database unavailable"):
        async with database.database_connection(test_settings):
            pytest.fail("Startup completed with an unavailable database")

    assert initialize.await_count == 10
    assert sleep.await_args_list == [call(2 ** attempt) for attempt in range(1, 10)]
    report.assert_called_once_with(
        failure, {"context": "database_connection_retry_exhausted", "attempts": 10}
    )
    client.close.assert_called_once_with()
