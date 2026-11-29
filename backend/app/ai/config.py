from app.core.config import EnvironmentSettings


class AIModuleConfig(EnvironmentSettings):
    """AI module configuration loaded from environment variables."""

    # LLM Provider Settings
    use_mock_llm: bool = False
    llm_providers_path: str = "llm_providers.json"

    # LLM Defaults (used when not overridden per-call)
    llm_max_tokens: int = 500
    llm_temperature: float = 0.7
    llm_timeout: int = 30

    # Chat Settings
    chat_max_tokens: int = 1000
    chat_temperature: float = 0.7
    max_journals_for_chat_context: int = 10
    llm_rate_limit: int = 10
