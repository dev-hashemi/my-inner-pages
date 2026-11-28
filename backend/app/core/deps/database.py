"""MongoDB connection lifecycle and Beanie document registration."""

from asyncio import sleep
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from beanie import init_beanie
from fastapi import Request
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.ai.db.models import LLMProvider
from app.auth.db.models import RefreshToken, User
from app.chat.db.models import Chat
from app.core.config import Settings
from app.core.error_monitoring import capture_exception
from app.core.logging import get_logger
from app.feedback.db.models import Feedback
from app.journals.db.models import Journal
from app.journals.db.tag_model import Tag
from app.memory.db.models import UserModel

logger = get_logger(__name__)


async def init_database(database: AsyncIOMotorDatabase) -> None:
    """Bind all application documents and indexes to the supplied database."""
    await init_beanie(
        database=database,
        document_models=[Journal, Tag, User, RefreshToken, UserModel, Chat, LLMProvider, Feedback],
        allow_index_dropping=True,
    )


@asynccontextmanager
async def database_connection(settings: Settings) -> AsyncIterator[AsyncIOMotorClient]:
    """Yield a ready client and close it on startup failure or shutdown."""
    max_attempts = 10
    client = None
    try:
        for attempt in range(1, max_attempts + 1):
            try:
                if client is None:
                    client = AsyncIOMotorClient(settings.mongo_url)
                await init_database(client[settings.database_name])
                break
            except Exception as exc:
                if attempt == max_attempts:
                    logger.error("database_connection_failed", error=str(exc))
                    capture_exception(
                        exc,
                        {"context": "database_connection_retry_exhausted", "attempts": attempt},
                    )
                    raise
                delay = 2 ** attempt
                logger.warning(
                    "database_connection_retry", attempt=attempt, max_retries=max_attempts,
                    delay=delay, error=str(exc),
                )
                await sleep(delay)

        logger.info("database_connected", database=settings.database_name)
        yield client
    finally:
        if client is not None:
            client.close()


async def get_client(request: Request) -> AsyncIOMotorClient:
    """Return the MongoDB client owned by the current ASGI lifespan."""
    return request.state.mongo_client
