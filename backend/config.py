"""Application configuration — loads environment variables via python-dotenv.

Fails closed: outside development mode a real SECRET_KEY and ENCRYPTION_KEY are required.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


class Config:
    ENV = os.getenv("FLASK_ENV", "production")
    DEBUG = _bool("FLASK_DEBUG")
    TESTING = False
    DEV_MODE = ENV == "development"

    SECRET_KEY = os.getenv("SECRET_KEY", "")
    # Fernet key (urlsafe base64, 32 bytes) for field-level encryption of secrets.
    ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "")

    DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
    # SQLAlchemy URL. Default: SQLite file inside DATA_DIR. PostgreSQL: postgresql+psycopg://...
    DATABASE_URL = os.getenv("DATABASE_URL", "")
    # Legacy v1 SQLite path (only used by the v1 → v2 migrator).
    LEGACY_DATABASE_PATH = os.getenv("DATABASE_PATH", "investdashboard.db")

    BASE_CURRENCY = os.getenv("BASE_CURRENCY", "EUR")
    TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", str(60 * 60 * 12)))
    ALLOW_REGISTRATION = _bool("ALLOW_REGISTRATION", "0")  # first user can always register

    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "")

    ALPHA_VANTAGE_KEY = os.getenv("ALPHA_VANTAGE_KEY", "")
    FINNHUB_KEY = os.getenv("FINNHUB_KEY", "")
    SERPAPI_KEY = os.getenv("SERPAPI_KEY", "")

    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    ASSISTANT_MODEL = os.getenv("ASSISTANT_MODEL", "")

    ENABLE_BANKING_APP_ID = os.getenv("ENABLE_BANKING_APP_ID", "")
    ENABLE_BANKING_KEY_PATH = os.getenv("ENABLE_BANKING_KEY_PATH", "")
    ENABLE_BANKING_REDIRECT_URL = os.getenv("ENABLE_BANKING_REDIRECT_URL", "")
    GOCARDLESS_SECRET_ID = os.getenv("GOCARDLESS_SECRET_ID", "")
    GOCARDLESS_SECRET_KEY = os.getenv("GOCARDLESS_SECRET_KEY", "")

    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))
    # Number of reverse proxies in front of the app (nginx in docker-compose = 1). 0 = trust no X-Forwarded-*.
    TRUST_PROXY = int(os.getenv("TRUST_PROXY", "0"))

    SCHEDULER_TIMEZONE = os.getenv("SCHEDULER_TIMEZONE", "Europe/Madrid")
    ENABLE_SCHEDULER = _bool("ENABLE_SCHEDULER", "1")
    # Disable all external network calls (prices/FX/news). Tests set this.
    OFFLINE = _bool("OFFLINE")

    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))

    @classmethod
    def database_url(cls) -> str:
        if cls.DATABASE_URL:
            url = cls.DATABASE_URL
            if url.startswith("postgres://"):  # Railway/Heroku style
                url = "postgresql+psycopg://" + url[len("postgres://"):]
            return url
        cls.DATA_DIR.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(cls.DATA_DIR / 'investdashboard_v2.db').as_posix()}"

    @classmethod
    def validate(cls) -> None:
        """Fail closed in non-development environments."""
        if cls.DEV_MODE or cls.TESTING:
            if not cls.SECRET_KEY:
                cls.SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
            return
        if not cls.SECRET_KEY or len(cls.SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be set (>=32 chars) outside development mode")
        if not cls.ENCRYPTION_KEY:
            raise RuntimeError(
                "ENCRYPTION_KEY must be set outside development mode. Generate one with: "
                "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
