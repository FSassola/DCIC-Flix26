"""Strict environment configuration for reviews-worker."""

from dataclasses import dataclass
import os

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())


def _require_env(name: str) -> str:
    """Return a non-empty environment variable or raise if missing or blank."""
    value = os.environ[name].strip()
    if not value:
        raise ValueError(f"Environment variable {name!r} must not be empty.")
    return value


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    mongo_uri: str
    mongo_db: str
    rabbitmq_url: str


def load_settings() -> Settings:
    """Load and validate all required configuration values."""
    return Settings(
        mongo_uri=_require_env("MONGO_URI"),
        mongo_db=_require_env("MONGO_DB"),
        rabbitmq_url=_require_env("RABBITMQ_URL"),
    )


settings = load_settings()
