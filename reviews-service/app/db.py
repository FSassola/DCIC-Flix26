from pymongo import MongoClient
from pymongo.collection import Collection

from app.config import get_settings

_client: MongoClient | None = None
_db_name: str | None = None


def init_db() -> None:
    global _client, _db_name
    settings = get_settings()
    _client = MongoClient(settings.mongo_uri)
    _db_name = settings.mongo_db


def close_db() -> None:
    global _client, _db_name
    if _client is not None:
        _client.close()
        _client = None
        _db_name = None


def get_reviews_collection() -> Collection:
    if _client is None or _db_name is None:
        init_db()
    return _client[_db_name]["reviews"]

