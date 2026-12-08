from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from app.config import Settings, load_settings

_client: Optional[MongoClient] = None
_db: Optional[Database] = None


def get_database(settings: Optional[Settings] = None) -> Database:
    """Return the shared MongoDB database handle, initializing it lazily."""
    global _client, _db
    if _db is not None:
        return _db
    cfg = settings or load_settings()
    _client = MongoClient(cfg.mongo_uri, serverSelectionTimeoutMS=5000)
    _db = _client[cfg.mongo_db]
    return _db


def close_database() -> None:
    """Close the MongoDB client connection if initialized."""
    global _client, _db
    if _client is not None:
        _client.close()
    _client = None
    _db = None


def parse_object_id(raw_id: str, field_name: str = "id") -> ObjectId:
    """Parse a 24-hex ObjectId string or raise a descriptive ValueError."""
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ValueError(f"{field_name} must be a non-empty ObjectId string")
    try:
        return ObjectId(raw_id.strip())
    except (InvalidId, TypeError) as exc:
        raise ValueError(f"Invalid ObjectId for {field_name}: {raw_id!r}") from exc


def movies_collection(db: Database) -> Collection:
    return db["movies"]


def reviews_collection(db: Database) -> Collection:
    return db["reviews"]


def audit_summary_collection(db: Database) -> Collection:
    return db["audit_summary"]


def audit_logs_collection(db: Database) -> Collection:
    return db["audit_logs"]


def system_status_collection(db: Database) -> Collection:
    return db["system_status"]
