from typing import Any

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query

from app.recommender import TOP_K_NEIGHBORS, engine

router = APIRouter()


@router.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "ready": engine.is_ready}


@router.get("/recommendations/movie/{movie_id}")
def recommendations_for_movie(
    movie_id: str,
    limit: int = Query(default=10, ge=1, le=TOP_K_NEIGHBORS),
) -> list[dict[str, Any]]:
    if not ObjectId.is_valid(movie_id):
        raise HTTPException(status_code=400, detail="Invalid movie_id format")
    if not engine.is_ready:
        raise HTTPException(status_code=503, detail="Recommendation index is not ready")

    results = engine.recommend_for_movie(movie_id, limit=limit)
    if results is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return results


@router.get("/recommendations/user/{user_id}")
def recommendations_for_user(
    user_id: str,
    limit: int = Query(default=10, ge=1, le=100),
) -> list[dict[str, Any]]:
    if not engine.is_ready:
        raise HTTPException(status_code=503, detail="Recommendation index is not ready")

    return engine.recommend_for_user(user_id, limit=limit)
