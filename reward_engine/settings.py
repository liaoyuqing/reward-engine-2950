"""Runtime settings: environment variables only, no secrets in code."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    actor: str = "reward-engine"
    schema: str | None = None


def load_settings() -> Settings:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("DATABASE_URL is not set; see .env.example")
    return Settings(
        database_url=url,
        actor=os.environ.get("REWARD_ENGINE_ACTOR", "reward-engine"),
        schema=os.environ.get("REWARD_SCHEMA") or None,
    )