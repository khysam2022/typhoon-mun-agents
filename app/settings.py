from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


DATABASE_URL = _env("DATABASE_URL", "sqlite:///./data/hub.db")
MODEL_API_KEY = _env("MODEL_API_KEY")
MODEL_BASE_URL = _env("MODEL_BASE_URL", "https://api.openai.com/v1").rstrip("/")
MODEL_NAME = _env("MODEL_NAME", "gpt-4o-mini")
HUB_TOKEN = _env("HUB_TOKEN")
KNOWLEDGE_TURN_LIMIT = int(_env("KNOWLEDGE_TURN_LIMIT", "10") or "10")
CORS_ORIGINS = [o.strip() for o in _env(
    "CORS_ORIGINS",
    "https://typhoon-mun.onrender.com,http://localhost:8000,http://127.0.0.1:8000",
).split(",") if o.strip()]

DATA_DIR = Path("data")
DATA_DIR.mkdir(parents=True, exist_ok=True)


def stub_mode() -> bool:
    return not bool(MODEL_API_KEY)
