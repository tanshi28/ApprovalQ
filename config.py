"""Application settings loaded from environment variables."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv() -> None:
    """Load key=value pairs from .env if present (plain Python, no extra library)."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development").lower()
APP_SECRET_KEY = os.getenv("APP_SECRET_KEY", "dev-only-secret-change-in-prod")
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "owner")
OWNER_PASSWORD = os.getenv("OWNER_PASSWORD", "owner123")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")

DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "approvalq.db"))
SHEETS_DIR = Path(os.getenv("SHEETS_DIR", str(BASE_DIR / "sheets")))
GLOSSARY_PATH = Path(os.getenv("GLOSSARY_PATH", str(BASE_DIR / "glossary.json")))

# LLM configuration
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL_V1 = os.getenv("LLM_MODEL_V1", "gpt-4o-mini")
LLM_MODEL_V2 = os.getenv("LLM_MODEL_V2", "gpt-4o")
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
DAILY_LLM_CALL_LIMIT = int(os.getenv("DAILY_LLM_CALL_LIMIT", "200"))

# Approximate pricing per 1M tokens for logging cost per call
LLM_INPUT_COST_PER_1M = float(os.getenv("LLM_INPUT_COST_PER_1M", "0.15"))
LLM_OUTPUT_COST_PER_1M = float(os.getenv("LLM_OUTPUT_COST_PER_1M", "0.60"))

# Security & hardening
LINK_EXPIRY_MINUTES = int(os.getenv("LINK_EXPIRY_MINUTES", "120"))
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.70"))

# Optional Telegram pilot settings
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_OWNER_CHAT_ID = os.getenv("TELEGRAM_OWNER_CHAT_ID", "")
