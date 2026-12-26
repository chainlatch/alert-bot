"""Environment-driven configuration for Chainlatch Alert Bot."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    bot_token: str
    db_path: str = "alert_bot.sqlite3"
    poll_interval: int = 60
    cooldown_minutes: int = 360
    max_alerts_per_chat: int = 20

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        token = (env.get("BOT_TOKEN") or "").strip()
        if not token:
            raise ValueError("BOT_TOKEN is missing. Put it in .env or the environment (never commit it).")
        return cls(
            bot_token=token,
            db_path=(env.get("DB_PATH") or "alert_bot.sqlite3").strip(),
            poll_interval=max(15, int(env.get("POLL_INTERVAL") or 60)),
            cooldown_minutes=max(1, int(env.get("COOLDOWN_MINUTES") or 360)),
            max_alerts_per_chat=max(1, int(env.get("MAX_ALERTS_PER_CHAT") or 20)),
        )
