import os
from dataclasses import dataclass
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    mongo_db: str


def get_settings() -> Settings:
    mongo_uri = os.environ["MONGO_URI"].strip()
    mongo_db = os.environ["MONGO_DB"].strip()
    if not mongo_uri or not mongo_db:
        raise RuntimeError("MONGO_URI and MONGO_DB must not be empty")
    return Settings(mongo_uri=mongo_uri, mongo_db=mongo_db)

