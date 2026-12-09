from datetime import datetime, timezone
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database

from app.config import MONGO_DB, MONGO_URI

_client: MongoClient | None = None


def get_client() -> MongoClient:
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI)
    return _client


def get_db() -> Database:
    return get_client()[MONGO_DB]


def close_db() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def fetch_all_movies() -> list[dict[str, Any]]:
    db = get_db()
    return list(db["movies"].find({}).sort([("_id", 1)]))


def fetch_all_reviews() -> list[dict[str, Any]]:
    db = get_db()
    return list(
        db["reviews"].find(
            {},
            {"_id": 0, "movie_id": 1, "user_id": 1, "rating": 1},
        )
    )


def is_data_cleaned() -> bool:
    db = get_db()
    doc = db["system_status"].find_one({"_id": "global"}, {"cleaned": 1})
    return bool(doc and doc.get("cleaned") is True)


def mark_indexing_if_ready() -> bool:
    db = get_db()
    result = db["system_status"].update_one(
        {"_id": "global", "state": "READY"},
        {
            "$set": {
                "state": "INDEXING",
                "recommender_ready": False,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    return result.modified_count > 0


def mark_recommender_ready() -> None:
    db = get_db()
    db["system_status"].update_one(
        {"_id": "global"},
        {
            "$set": {
                "state": "READY",
                "recommender_ready": True,
                "updated_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
