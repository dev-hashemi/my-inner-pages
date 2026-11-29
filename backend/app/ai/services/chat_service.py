from collections.abc import AsyncGenerator

from app.ai.config import AIModuleConfig
from app.ai.integrations.base import LLMClient
from app.ai.prompts.chat import build_system_prompt as format_system_prompt
from app.ai.prompts.chat import format_conversation_prompt
from app.ai.rumination import RUMINATION_THRESHOLD
from app.core.logging import get_logger
from app.journals.db.repository import JournalRepository
from app.memory.facade import MemoryFacade

logger = get_logger(__name__)


class ChatService:
    def __init__(
        self,
        llm_client: LLMClient,
        memory_service: MemoryFacade,
        journal_repository: JournalRepository,
        config: AIModuleConfig,
    ) -> None:
        self.llm_client = llm_client
        self.memory_service = memory_service
        self.journal_repository = journal_repository
        self.config = config

    async def _is_ruminating(self, user_id: str) -> bool:
        journals, _ = await self.journal_repository.find_all_by_user(
            user_id=user_id, limit=1
        )
        if not journals:
            return False
        latest = journals[0]
        if latest.rumination_index is None:
            return False
        return latest.rumination_index >= RUMINATION_THRESHOLD

    async def build_system_prompt(self, user_id: str, history: list[dict] | None = None) -> str:
        is_ruminating = await self._is_ruminating(user_id)
        if is_ruminating:
            logger.info("rumination_gate_active", user_id=user_id)
            return format_system_prompt("", is_ruminating=True)

        context = await self.memory_service.build_injected_context(
            user_id=user_id, chat_history=history
        )
        return format_system_prompt(context, is_ruminating=False)

    async def chat_stream(
        self,
        system_prompt: str,
        user_message: str,
        history: list[dict],
    ) -> AsyncGenerator[str, None]:
        prompt = format_conversation_prompt(user_message, history)

        async for token in self.llm_client.generate_stream(
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=self.config.chat_max_tokens,
            temperature=self.config.chat_temperature,
        ):
            yield token
