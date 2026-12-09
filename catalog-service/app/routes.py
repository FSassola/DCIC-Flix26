import re
from typing import Any, Optional
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query
from pymongo import ASCENDING
from app.database import get_movies_collection
from app.serializers import serialize_movie

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/movies")
def list_movies(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    genre: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    year: Optional[int] = Query(None),
) -> dict[str, Any]:
    collection = get_movies_collection()

    query: dict[str, Any] = {}
    if genre and genre.strip():
        query["genres"] = genre.strip()
    if search and search.strip():
        query["title"] = {"$regex": re.escape(search.strip()), "$options": "i"}
    if year is not None:
        query["year"] = year

    total = collection.count_documents(query)
    skip = (page - 1) * limit
    cursor = (
        collection.find(query)
        .sort([("title", ASCENDING), ("_id", ASCENDING)])
        .skip(skip)
        .limit(limit)
    )
    items = [serialize_movie(doc) for doc in cursor]

    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/movies/{movie_id}")
def get_movie(movie_id: str) -> dict[str, Any]:
    if not ObjectId.is_valid(movie_id):
        raise HTTPException(status_code=400, detail="Invalid movie_id format")

    collection = get_movies_collection()
    doc = collection.find_one({"_id": ObjectId(movie_id)})
    if doc is None:
        raise HTTPException(status_code=404, detail="Movie not found")

    return serialize_movie(doc)


@router.get("/genres")
def list_genres() -> list[str]:
    collection = get_movies_collection()
    raw_genres = collection.distinct("genres")
    genres = {
        g.strip()
        for g in raw_genres
        if isinstance(g, str) and g.strip()
    }
    return sorted(genres)

