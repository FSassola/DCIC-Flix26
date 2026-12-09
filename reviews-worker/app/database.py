"""MongoDB persistence layer for reviews-worker."""

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import MongoClient, ReturnDocument
from pymongo.collection import Collection


ANONYMOUS_USER_ID = "usr_0000"


class ReviewDatabase:
    """Manages MongoDB connectivity and idempotent review persistence."""

    def __init__(self, mongo_uri: str, mongo_db: str) -> None:
        self._client: MongoClient[dict[str, Any]] = MongoClient(
            mongo_uri,
            serverSelectionTimeoutMS=5000,
        )
        self._db = self._client[mongo_db]
        self._reviews: Collection[dict[str, Any]] = self._db["reviews"]

    def _resolve_user_identity(self, user_id: str) -> tuple[str | None, str | None]:
        """Look up existing user_name and user_email from prior reviews of this user."""
        existing = self._reviews.find_one(
            {
                "user_id": user_id,
                "user_name": {"$type": "string", "$regex": r"\S", "$ne": user_id},
            },
            projection={"_id": 0, "user_name": 1, "user_email": 1},
        )
        if not existing:
            return None, None
        raw_name = existing.get("user_name")
        raw_email = existing.get("user_email")
        resolved_name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None
        resolved_email = raw_email.strip() if isinstance(raw_email, str) and raw_email.strip() else None
        return resolved_name, resolved_email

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

        if user_id == ANONYMOUS_USER_ID:
            document: dict[str, Any] = {
                "movie_id": movie_id,
                "user_id": user_id,
                "user_name": user_name if user_name is not None else "Anonymous",
                "user_email": user_email if user_email is not None else "",
                "rating": rating,
                "comment": comment,
                "date": now,
                "rating_imputed_by_llm": False,
            }
            insert_result = self._reviews.insert_one(document)
            document["_id"] = insert_result.inserted_id
            return document

        resolved_name = user_name
        resolved_email = user_email
        if resolved_name is None or resolved_email is None:
            existing_name, existing_email = self._resolve_user_identity(user_id)
            if resolved_name is None:
                resolved_name = existing_name
            if resolved_email is None:
                resolved_email = existing_email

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

        if resolved_name is not None:
            set_fields["user_name"] = resolved_name
        else:
            set_on_insert["user_name"] = user_id

        if resolved_email is not None:
            set_fields["user_email"] = resolved_email
        else:
            set_on_insert["user_email"] = ""

        return self._reviews.find_one_and_update(
            {"movie_id": movie_id, "user_id": user_id},
            {
                "$set": set_fields,
                "$setOnInsert": set_on_insert,
                "$unset": {"translations": ""},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )

    def close(self) -> None:
        """Close the underlying MongoDB client."""
        self._client.close()
