from unittest.mock import AsyncMock, Mock

import pytest
from pymongo.errors import AutoReconnect

from app.chat.db import repository
from app.chat.db.repository import ChatRepository
from app.core.exceptions import RepositoryException


@pytest.mark.asyncio
async def test_database_failure_keeps_operation_and_context(monkeypatch: pytest.MonkeyPatch) -> None:
    failure = AutoReconnect("connection interrupted")
    repo = ChatRepository()
    repo.model = Mock()
    repo.model.find.return_value.count = AsyncMock(side_effect=failure)
    logger = Mock()
    monkeypatch.setattr(repository, "logger", logger)

    with pytest.raises(RepositoryException) as caught:
        await repo.count_by_user("reader")

    assert str(caught.value) == "Failed to count chats: connection interrupted"
    assert caught.value.details == {"user_id": "reader", "error": str(failure)}
    assert caught.value.__cause__ is failure
    logger.error.assert_called_once_with("chat_count_failed", user_id="reader", error=str(failure))
