from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", f"sqlite:///{(ROOT_DIR / 'turfsplit.db').as_posix()}")
    secret_key: str = os.getenv("SECRET_KEY", "dev-insecure-change-me")
    session_ttl_hours: int = int(os.getenv("SESSION_TTL_HOURS", "12"))
    cookie_secure: bool = _as_bool(os.getenv("COOKIE_SECURE"), default=False)
    cookie_samesite: str = os.getenv("COOKIE_SAMESITE", "lax").strip().lower()
    allowed_origins: tuple[str, ...] = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    )
    login_rate_limit: int = int(os.getenv("LOGIN_RATE_LIMIT", "5"))
    public_write_rate_limit: int = int(os.getenv("PUBLIC_WRITE_RATE_LIMIT", "25"))
    api_rate_limit: int = int(os.getenv("API_RATE_LIMIT", "180"))
    demo_mode: bool = _as_bool(os.getenv("DEMO_MODE"), default=False)
    seed_manager_email: str = os.getenv("SEED_MANAGER_EMAIL", "manager@turfsplit.local")
    seed_manager_password: str = os.getenv("SEED_MANAGER_PASSWORD", "turf-manager-demo")
    seed_groundsman_email: str = os.getenv("SEED_GROUNDSMAN_EMAIL", "grounds@turfsplit.local")
    seed_groundsman_password: str = os.getenv("SEED_GROUNDSMAN_PASSWORD", "turf-grounds-demo")
    venue_name: str = os.getenv("VENUE_NAME", "TurfSplit Arena")
    currency_symbol: str = os.getenv("CURRENCY_SYMBOL", "₹")
    open_hour: int = int(os.getenv("OPEN_HOUR", "7"))
    close_hour: int = int(os.getenv("CLOSE_HOUR", "22"))
    standby_offer_minutes: int = int(os.getenv("STANDBY_OFFER_MINUTES", "5"))


settings = Settings()
