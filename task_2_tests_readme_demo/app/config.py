"""Environment-driven application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def parse_api_keys(raw: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if ":" in item:
            key, user_id = item.split(":", 1)
            mapping[key.strip()] = user_id.strip()
    return mapping


def parse_cors_origins(raw: str) -> list[str]:
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@dataclass
class Settings:
    app_name: str = os.getenv("APP_NAME", "AI Chat Application (Part 2)")
    database_path: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", f"sqlite:///{BASE_DIR / 'task2_chat.db'}"
        ).replace("sqlite:///", "")
    )
    api_keys: dict[str, str] = field(
        default_factory=lambda: parse_api_keys(
            os.getenv("APP_API_KEYS", "dev-alice-key:alice,dev-bob-key:bob")
        )
    )
    cors_origins: list[str] = field(
        default_factory=lambda: parse_cors_origins(
            os.getenv(
                "CORS_ORIGINS",
                "http://localhost:8000,http://127.0.0.1:8000,"
                "http://localhost:3000,http://127.0.0.1:3000",
            )
        )
    )
    rate_limit_max_requests: int = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "5"))
    rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    llm_stream_delay_seconds: float = float(os.getenv("LLM_STREAM_DELAY_SECONDS", "0.04"))
    cost_per_1k_tokens_usd: float = float(os.getenv("COST_PER_1K_TOKENS_USD", "0.002"))


settings = Settings()
