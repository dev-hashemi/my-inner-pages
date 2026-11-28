from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.ai.config import AIModuleConfig
from app.ai.db.repository import LLMProviderRepository
from app.ai.integrations.litellm_client import LiteLLMClient
from app.ai.integrations.mock_llm_client import MockLLMClient
from app.ai.llm_provider import get_ai_config, get_llm_client, reload_llm_client

pytestmark = pytest.mark.asyncio

async def test_unauthenticated_cannot_reload(client: AsyncClient):
    response = await client.post("/api/v0/admin/llm/reload")
    assert response.status_code == 401

async def test_non_admin_cannot_reload(authenticated_client: AsyncClient):
    response = await authenticated_client.post("/api/v0/admin/llm/reload")
    assert response.status_code == 403

async def test_admin_can_force_reload(admin_client: AsyncClient):
    response = await admin_client.post("/api/v0/admin/llm/reload")
    assert response.status_code == 200
    assert response.json()["status"] == "success"


async def test_admin_reload_updates_shared_client(
    app: FastAPI, admin_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise real provider selection while keeping inference offline."""
    config = AIModuleConfig(use_mock_llm=False)
    repository = LLMProviderRepository()
    router = Mock()
    monkeypatch.setattr("litellm.Router", router)
    app.dependency_overrides[get_ai_config] = lambda: config

    try:
        response = await admin_client.put("/api/v0/admin/llm/providers", json=[
            {"model_name": "default", "litellm_params": {"model": "openai/test-model"}},
        ])
        assert response.status_code == 200
        client = await get_llm_client(config, repository)
        assert isinstance(client, LiteLLMClient)
        router.assert_called_once()

        await repository.replace_providers([])
        response = await admin_client.post("/api/v0/admin/llm/reload")
        assert response.status_code == 200
        assert isinstance(await get_llm_client(config, repository), MockLLMClient)
    finally:
        await reload_llm_client(AIModuleConfig(use_mock_llm=True), repository)
