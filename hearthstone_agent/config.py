from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


# Paste your key here if you explicitly prefer a hard-coded key. Keeping it in the
# MAFIA_API_KEY environment variable is safer and takes precedence.
HARDCODED_MAFIA_API_KEY = "PASTE_YOUR_MAFIA_API_KEY_HERE"


@dataclass(frozen=True, slots=True)
class Settings:
    api_key: str
    base_url: str = "https://api.appintheloop.com/v1"
    model: str = "gpt-5.6-sol"
    reasoning_effort: str = "high"
    cache_dir: Path = Path.home() / ".cache" / "hearthstone-card-agent"
    max_tool_rounds: int = 8
    history_messages: int = 12

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            api_key=os.getenv("MAFIA_API_KEY", HARDCODED_MAFIA_API_KEY),
            base_url=os.getenv("MAFIA_BASE_URL", "https://api.appintheloop.com/v1").rstrip("/"),
            model=os.getenv("MAFIA_MODEL", "gpt-5.6-sol"),
            reasoning_effort=os.getenv("MAFIA_REASONING_EFFORT", "high"),
            cache_dir=Path(
                os.getenv(
                    "HS_CARD_CACHE_DIR",
                    str(Path.home() / ".cache" / "hearthstone-card-agent"),
                )
            ).expanduser(),
        )

    def validate(self) -> None:
        if not self.api_key or self.api_key == HARDCODED_MAFIA_API_KEY:
            raise ValueError(
                "Mafia API key is missing. Set MAFIA_API_KEY or replace "
                "HARDCODED_MAFIA_API_KEY in hearthstone_agent/config.py."
            )

