import json
from collections.abc import AsyncIterator
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.ai.integrations.base import LLMClient
from app.ai.llm_provider import get_llm_client
from app.chat.db.models import Chat


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_stream_preserves_token_order_and_persists_partial_replies(
    app: FastAPI, authenticated_client: AsyncClient, fails: bool
) -> None:
    async def generate_stream(**kwargs: object) -> AsyncIterator[str]:
        yield "first"
        yield " second"
        if fails:
            raise RuntimeError("provider disconnected")

    llm = Mock(spec=LLMClient)
    llm.generate_stream = generate_stream
    app.dependency_overrides[get_llm_client] = lambda: llm

    response = await authenticated_client.post(
        "/api/v0/chat/stream", json={"content": "hello", "message_id": "client-message"}
    )

    assert response.status_code == 200
    events = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.splitlines()
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    chat_id = events[0][1]["chat_id"]
    assert events[:4] == [
        ("context_loaded", {"chat_id": chat_id}),
        ("ack", {"message_id": "client-message"}),
        ("token", {"content": "first"}),
        ("token", {"content": " second"}),
    ]
    terminal = ("error", {"content": "An unexpected error occurred during generation."}) if fails else (
        "done", {"chat_id": chat_id, "is_first": True}
    )
    assert events[4:] == [terminal]
    chat = await Chat.get(chat_id)
    assert [(message.role, message.content) for message in chat.messages] == [
        ("user", "hello"), ("assistant", "first second")
    ]
