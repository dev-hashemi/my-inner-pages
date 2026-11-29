from datetime import datetime, timezone
from typing import Optional
from beanie import PydanticObjectId
from beanie.odm.queries.update import UpdateResponse
from pydantic import ValidationError

from app.chat.db.models import Chat, ChatMessage
from app.core.logging import get_logger
from app.core.repository import repository_errors

logger = get_logger(__name__)


class ChatRepository:
    def __init__(self):
        self.model = Chat

    async def create(
        self,
        user_id: str,
        title: str = "",
        linked_entry_id: Optional[str] = None,
    ) -> Chat:
        with repository_errors(logger, "chat_create_failed", "create chat", user_id=user_id):
            chat = Chat(
                user_id=user_id,
                title=title,
                linked_entry_id=linked_entry_id,
            )
            await chat.insert()
            logger.info("chat_created", chat_id=str(chat.id), user_id=user_id)
            return chat

    async def find_by_id(
        self,
        chat_id: PydanticObjectId,
        user_id: str,
    ) -> Optional[Chat]:
        with repository_errors(logger, "chat_find_failed", "find chat", chat_id=str(chat_id)):
            return await self.model.find_one(
                {"_id": chat_id, "user_id": user_id}
            )

    async def find_all_by_user(
        self,
        user_id: str,
        skip: int = 0,
        limit: int = 50,
    ) -> list[Chat]:
        with repository_errors(logger, "chat_list_failed", "list chats", user_id=user_id):
            collection = self.model.get_motor_collection()
            cursor = collection.find({"user_id": user_id}).sort(
                "updated_at", -1
            ).skip(skip).limit(limit)
            raw_docs = await cursor.to_list()

        chats: list[Chat] = []
        for doc in raw_docs:
            try:
                chats.append(self.model.model_validate(doc))
            except ValidationError as e:
                logger.warning(
                    "skipping_invalid_chat",
                    chat_id=str(doc.get("_id")),
                    error=str(e),
                    user_id=user_id,
                )
        return chats

    async def count_by_user(
        self,
        user_id: str,
    ) -> int:
        with repository_errors(logger, "chat_count_failed", "count chats", user_id=user_id):
            return await self.model.find(
                {"user_id": user_id}
            ).count()

    async def append_message(
        self,
        chat_id: PydanticObjectId,
        user_id: str,
        role: str,
        content: str,
    ) -> Optional[Chat]:
        with repository_errors(logger, "chat_append_failed", "append message", chat_id=str(chat_id)):
            message = ChatMessage(role=role, content=content)
            chat = await self.model.find_one(
                {"_id": chat_id, "user_id": user_id}
            ).update(
                {"$push": {"messages": message.model_dump()}, "$set": {"updated_at": datetime.now(timezone.utc)}},
                response_type=UpdateResponse.NEW_DOCUMENT,
            )
            if not chat:
                return None

            logger.info(
                "chat_message_appended",
                chat_id=str(chat_id),
                role=role,
                content_length=len(content),
            )
            return chat

    async def truncate_messages(
        self,
        chat_id: PydanticObjectId,
        user_id: str,
        keep_count: int,
    ) -> Optional[Chat]:
        with repository_errors(
            logger, "chat_truncate_failed", "truncate chat messages", chat_id=str(chat_id)
        ):
            chat = await self.model.find_one(
                {"_id": chat_id, "user_id": user_id}
            ).update(
                {"$push": {"messages": {"$each": [], "$slice": keep_count}}, "$set": {"updated_at": datetime.now(timezone.utc)}},
                response_type=UpdateResponse.NEW_DOCUMENT,
            )
            if not chat:
                return None

            logger.info(
                "chat_messages_truncated",
                chat_id=str(chat_id),
                kept=keep_count,
            )
            return chat

    async def update_title(
        self,
        chat_id: PydanticObjectId,
        user_id: str,
        title: str,
    ) -> Optional[Chat]:
        with repository_errors(
            logger, "chat_title_update_failed", "update chat title", chat_id=str(chat_id)
        ):
            chat = await self.model.find_one(
                {"_id": chat_id, "user_id": user_id}
            ).update(
                {"$set": {"title": title, "updated_at": datetime.now(timezone.utc)}},
                response_type=UpdateResponse.NEW_DOCUMENT,
            )
            if chat:
                logger.info("chat_title_updated", chat_id=str(chat_id))
            return chat

    async def delete(
        self,
        chat_id: PydanticObjectId,
        user_id: str,
    ) -> bool:
        with repository_errors(logger, "chat_delete_failed", "delete chat", chat_id=str(chat_id)):
            res = await self.model.find_one(
                {"_id": chat_id, "user_id": user_id}
            ).delete()
            if res and res.deleted_count > 0:
                logger.info("chat_deleted", chat_id=str(chat_id), user_id=user_id)
                return True
            return False
