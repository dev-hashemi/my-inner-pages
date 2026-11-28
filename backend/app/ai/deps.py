"""Wire AI chat and provider administration into the API."""

from fastapi import Depends

from app.ai.config import AIModuleConfig
from app.ai.db.repository import LLMProviderRepository
from app.ai.facade.chat_facade import ChatFacade
from app.ai.integrations.base import LLMClient
from app.ai.llm_provider import get_ai_config, get_llm_client, get_llm_provider_repository
from app.ai.services.chat_service import ChatService
from app.ai.services.llm_admin_service import LLMAdminService
from app.chat.deps import get_chat_facade as get_chat_persistence_facade
from app.chat.facade import ChatPersistenceFacade
from app.journals.db.repository import JournalRepository
from app.journals.deps import get_journal_repository
from app.memory.deps import get_memory_facade
from app.memory.facade import MemoryFacade


def get_chat_service(
    llm_client: LLMClient = Depends(get_llm_client),
    memory_service: MemoryFacade = Depends(get_memory_facade),
    journal_repository: JournalRepository = Depends(get_journal_repository),
    config: AIModuleConfig = Depends(get_ai_config),
) -> ChatService:
    return ChatService(
        llm_client=llm_client,
        memory_service=memory_service,
        journal_repository=journal_repository,
        config=config,
    )


def get_chat_facade(
    chat_service: ChatService = Depends(get_chat_service),
    chat_persistence: ChatPersistenceFacade = Depends(get_chat_persistence_facade),
    config: AIModuleConfig = Depends(get_ai_config),
) -> ChatFacade:
    return ChatFacade(
        chat_service=chat_service,
        chat_persistence=chat_persistence,
        config=config,
    )


def get_llm_admin_service(
    config: AIModuleConfig = Depends(get_ai_config),
    repository: LLMProviderRepository = Depends(get_llm_provider_repository),
) -> LLMAdminService:
    return LLMAdminService(config=config, repository=repository)
