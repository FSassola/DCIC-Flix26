import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    mongo_db: str


def get_settings() -> Settings:
    mongo_uri = os.getenv("MONGO_URI", "").strip()
    mongo_db = os.getenv("MONGO_DB", "").strip()

    missing = []
    if not mongo_uri:
        missing.append("MONGO_URI")
    if not mongo_db:
        missing.append("MONGO_DB")

    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

    return Settings(mongo_uri=mongo_uri, mongo_db=mongo_db)

