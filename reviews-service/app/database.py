from typing import Optional
from pymongo import MongoClient
from pymongo.collection import Collection
from app.config import get_settings

_client: Optional[MongoClient] = None
_db_name: Optional[str] = None


def connect_to_mongo() -> None:
    global _client, _db_name
    settings = get_settings()
    _client = MongoClient(settings.mongo_uri)
    _db_name = settings.mongo_db


def close_mongo_connection() -> None:
    global _client, _db_name
    if _client is not None:
        _client.close()
        _client = None
        _db_name = None


def get_reviews_collection() -> Collection:
    if _client is None or _db_name is None:
        raise RuntimeError("MongoDB client is not initialized")
    return _client[_db_name]["reviews"]
