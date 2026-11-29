from pydantic_settings import SettingsConfigDict

from app.core.config import EnvironmentSettings


class ChatModuleConfig(EnvironmentSettings):
    model_config = SettingsConfigDict(env_prefix="CHAT_")

    max_messages_for_context: int = 20
    max_title_length: int = 100
