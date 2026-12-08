"""MongoDB persistence layer for reviews-worker."""

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import MongoClient, ReturnDocument
from pymongo.collection import Collection


class ReviewDatabase:
    """Manages MongoDB connectivity and idempotent review persistence."""

    def __init__(self, mongo_uri: str, mongo_db: str) -> None:
        self._client: MongoClient[dict[str, Any]] = MongoClient(
            mongo_uri,
            serverSelectionTimeoutMS=5000,
        )
        self._db = self._client[mongo_db]
        self._reviews: Collection[dict[str, Any]] = self._db["reviews"]

    def upsert_review(
        self,
        movie_id: ObjectId,
        user_id: str,
        rating: int,
        comment: str,
        user_name: str | None = None,
        user_email: str | None = None,
    ) -> dict[str, Any]:
        """Insert a review or update the existing vote for the same user and movie."""
        now = datetime.now(timezone.utc)
        set_fields: dict[str, Any] = {
            "rating": rating,
            "comment": comment,
            "date": now,
            "rating_imputed_by_llm": False,
        }
        set_on_insert: dict[str, Any] = {
            "movie_id": movie_id,
            "user_id": user_id,
        }

        if user_name is not None:
            set_fields["user_name"] = user_name
        else:
            set_on_insert["user_name"] = (
                "Anonymous" if user_id == "usr_0000" else user_id
            )

        if user_email is not None:
            set_fields["user_email"] = user_email
        else:
            set_on_insert["user_email"] = ""

        return self._reviews.find_one_and_update(
            {"movie_id": movie_id, "user_id": user_id},
            {
                "$set": set_fields,
                "$setOnInsert": set_on_insert,
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )

    def close(self) -> None:
        """Close the underlying MongoDB client."""
        self._client.close()
