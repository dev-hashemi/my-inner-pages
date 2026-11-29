from pathlib import Path

import pytest

from app.ai.config import AIModuleConfig
from app.auth.config import AuthModuleConfig
from app.chat.config import ChatModuleConfig
from app.core.config import Settings
from app.memory.config import MemoryModuleConfig


def test_modules_share_dotenv_rules_and_preserve_prefixes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "APP_NAME=From file\nCHAT_MAX_TITLE_LENGTH=45\nMEMORY_MAX_CONTEXT_LIMIT=7\n"
        "ACCESS_TOKEN_EXPIRE_MINUTES=9\nLLM_TIMEOUT=11\nUNRELATED_FIELD=ignored\n"
    )
    monkeypatch.setenv("chat_max_title_length", "31")

    assert Settings(_env_file=dotenv).app_name == "From file"
    assert ChatModuleConfig(_env_file=dotenv).max_title_length == 31
    assert MemoryModuleConfig(_env_file=dotenv).max_context_limit == 7
    assert AuthModuleConfig(_env_file=dotenv).access_token_expire_minutes == 9
    assert AIModuleConfig(_env_file=dotenv).llm_timeout == 11
