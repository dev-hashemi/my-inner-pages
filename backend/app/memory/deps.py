from fastapi import Depends

from app.ai.integrations.base import LLMClient
from app.ai.llm_provider import get_llm_client
from app.journals.db.repository import JournalRepository
from app.journals.deps import get_journal_repository
from app.memory.config import MemoryModuleConfig
from app.memory.db.repository import UserModelRepository
from app.memory.facade import MemoryFacade
from app.memory.user_model_updater import UserModelUpdater


def get_memory_config() -> MemoryModuleConfig:
    return MemoryModuleConfig()


def get_user_model_repository() -> UserModelRepository:
    return UserModelRepository()


def get_memory_facade(
    journal_repository: JournalRepository = Depends(get_journal_repository),
    user_model_repository: UserModelRepository = Depends(get_user_model_repository),
    config: MemoryModuleConfig = Depends(get_memory_config)
) -> MemoryFacade:
    return MemoryFacade(
        journal_repository=journal_repository,
        user_model_repository=user_model_repository,
        config=config
    )


def get_user_model_updater(
    user_model_repository: UserModelRepository = Depends(get_user_model_repository),
    journal_repository: JournalRepository = Depends(get_journal_repository),
    llm_client: LLMClient = Depends(get_llm_client),
    config: MemoryModuleConfig = Depends(get_memory_config),
) -> UserModelUpdater:
    return UserModelUpdater(
        user_model_repository=user_model_repository,
        journal_repository=journal_repository,
        llm_client=llm_client,
        config=config,
    )
