from contextlib import asynccontextmanager
from typing import Any

from bson import ObjectId
from fastapi import FastAPI, HTTPException, Query
from pymongo import ASCENDING, DESCENDING

from app.db import close_db, get_reviews_collection, init_db
from app.serializers import serialize_review

ANONYMOUS_USER_ID = "usr_0000"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    try:
        yield
    finally:
        close_db()


app = FastAPI(title="reviews-service", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/reviews/movie/{movie_id}")
def get_reviews_by_movie(
    movie_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    if not ObjectId.is_valid(movie_id):
        raise HTTPException(status_code=400, detail="Invalid movie_id")

    collection = get_reviews_collection()
    query = {"movie_id": ObjectId(movie_id)}
    total = collection.count_documents(query)
    skip = (page - 1) * limit

    cursor = (
        collection.find(query)
        .sort("date", DESCENDING)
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


@app.get("/users")
def get_users() -> list[dict[str, Any]]:
    collection = get_reviews_collection()
    pipeline = [
        {
            "$match": {
                "user_id": {"$exists": True, "$nin": [None, "", ANONYMOUS_USER_ID]}
            }
        },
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
    return list(collection.aggregate(pipeline))

