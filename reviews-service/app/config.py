import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    mongo_db: str


def get_settings() -> Settings:
    return Settings(
        mongo_uri=_require_env("MONGO_URI"),
        mongo_db=_require_env("MONGO_DB"),
    )

