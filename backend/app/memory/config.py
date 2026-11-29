from pydantic_settings import SettingsConfigDict

from app.core.config import EnvironmentSettings


class MemoryModuleConfig(EnvironmentSettings):
    """Memory module specific configuration, loadable from environment variables."""

    model_config = SettingsConfigDict(env_prefix="MEMORY_")

    max_context_limit: int = 50

    max_journals_for_context: int = 5

    max_journals_for_updater: int = 50
    min_entries_for_update: int = 1
    update_after_entries: int = 5
    update_after_words: int = 5000
    updater_max_tokens: int = 2500
    updater_temperature: float = 0.3
