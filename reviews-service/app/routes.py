from typing import Any
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query
from pymongo import ASCENDING, DESCENDING
from app.database import get_reviews_collection
from app.serializers import serialize_review, serialize_user

ANONYMOUS_USER_ID = "usr_0000"

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/reviews/movie/{movie_id}")
def list_movie_reviews(
    movie_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    if not ObjectId.is_valid(movie_id):
        raise HTTPException(status_code=400, detail="Invalid movie_id format")

    collection = get_reviews_collection()
    query = {"movie_id": ObjectId(movie_id)}
    total = collection.count_documents(query)
    skip = (page - 1) * limit
    cursor = (
        collection.find(query)
        .sort([("date", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    items = [serialize_review(doc) for doc in cursor]

    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/users")
def list_users() -> list[dict[str, Any]]:
    collection = get_reviews_collection()
    pipeline = [
        {
            "$match": {
                "user_id": {"$exists": True, "$nin": [None, "", ANONYMOUS_USER_ID]}
            }
        },
        {"$sort": {"user_id": ASCENDING, "date": DESCENDING, "_id": DESCENDING}},
        {
            "$group": {
                "_id": "$user_id",
                "user_name": {"$first": "$user_name"},
            }
        },
        {"$sort": {"_id": ASCENDING}},
        {
            "$project": {
                "_id": 0,
                "user_id": "$_id",
                "user_name": 1,
            }
        },
    ]
    return [serialize_user(doc) for doc in collection.aggregate(pipeline)]


@router.get("/users/{user_id}")
def get_user(user_id: str) -> dict[str, Any]:
    collection = get_reviews_collection()
    doc = collection.find_one(
        {
            "user_id": user_id,
            "user_name": {"$type": "string", "$regex": r"\S"},
        },
        projection={"_id": 0, "user_name": 1},
    )
    return serialize_user(
        {
            "user_id": user_id,
            "user_name": doc["user_name"] if doc else None,
        }
    )
