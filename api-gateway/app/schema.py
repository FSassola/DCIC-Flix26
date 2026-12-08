import asyncio
from typing import Any, Optional

import httpx
import strawberry
from graphql import GraphQLError

import random
import re

from app.config import (
    CATALOG_SERVICE_URL,
    RECOMMENDATIONS_SERVICE_URL,
    REVIEWS_SERVICE_URL,
)
from app.messaging import SystemState, publish_review


async def _request_json(
    http_client: httpx.AsyncClient,
    url: str,
    service_name: str,
    params: Optional[dict[str, Any]] = None,
) -> Any:
    try:
        response = await http_client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise GraphQLError(
            f"{service_name} timed out.",
            extensions={"code": "GATEWAY_TIMEOUT", "service": service_name},
        ) from exc
    except httpx.RequestError as exc:
        raise GraphQLError(
            f"{service_name} is unreachable.",
            extensions={"code": "SERVICE_UNAVAILABLE", "service": service_name},
        ) from exc

    if response.status_code >= 400:
        detail = None
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = body.get("detail") or body.get("message")
        except Exception:
            pass

        if response.status_code == 400:
            raise GraphQLError(
                detail or f"Invalid request to {service_name}.",
                extensions={
                    "code": "BAD_USER_INPUT",
                    "status": 400,
                    "service": service_name,
                },
            )
        if response.status_code == 404:
            raise GraphQLError(
                detail or f"Resource not found in {service_name}.",
                extensions={
                    "code": "NOT_FOUND",
                    "status": 404,
                    "service": service_name,
                },
            )
        if response.status_code == 503:
            raise GraphQLError(
                detail or f"{service_name} is currently unavailable.",
                extensions={
                    "code": "SERVICE_UNAVAILABLE",
                    "status": 503,
                    "service": service_name,
                },
            )
        raise GraphQLError(
            detail or f"{service_name} returned HTTP {response.status_code}.",
            extensions={
                "code": "UPSTREAM_ERROR",
                "status": response.status_code,
                "service": service_name,
            },
        )

    return response.json()


@strawberry.type
class ImdbInfo:
    rating: Optional[float] = None
    votes: Optional[int] = None
    id: Optional[int] = None


@strawberry.type
class Review:
    id: strawberry.ID
    movie_id: strawberry.ID
    user_id: str
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    rating: int = 0
    comment: Optional[str] = None
    date: Optional[str] = None
    rating_imputed_by_llm: bool = False


@strawberry.type
class PaginatedReviews:
    items: list[Review]
    total: int
    page: int
    limit: int


@strawberry.type
class RecommendedMovie:
    id: strawberry.ID
    title: Optional[str] = None
    year: Optional[int] = None
    runtime: Optional[int] = None
    genres: list[str] = strawberry.field(default_factory=list)
    plot: Optional[str] = None
    poster: Optional[str] = None
    imdb: Optional[ImdbInfo] = None
    score: Optional[float] = None


def _safe_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        match = re.search(r"\d+", value)
        if match:
            return int(match.group())
    return None

def _safe_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _map_imdb(data: Optional[dict[str, Any]]) -> Optional[ImdbInfo]:
    if not isinstance(data, dict):
        return None
    return ImdbInfo(
        rating=_safe_float(data.get("rating")),
        votes=_safe_int(data.get("votes")),
        id=_safe_int(data.get("id")),
    )


def _map_review(data: dict[str, Any]) -> Review:
    return Review(
        id=strawberry.ID(str(data.get("_id", ""))),
        movie_id=strawberry.ID(str(data.get("movie_id", ""))),
        user_id=str(data.get("user_id", "")),
        user_name=data.get("user_name"),
        user_email=data.get("user_email"),
        rating=_safe_int(data.get("rating")) or 0,
        comment=data.get("comment"),
        date=data.get("date"),
        rating_imputed_by_llm=bool(data.get("rating_imputed_by_llm", False)),
    )


def _map_recommended_movie(data: dict[str, Any]) -> RecommendedMovie:
    movie_data = data.get("movie") if isinstance(data.get("movie"), dict) else data
    raw_id = movie_data.get("_id") or movie_data.get("movie_id") or data.get("movie_id") or ""
    raw_score = data.get("score")
    if raw_score is None:
        raw_score = data.get("similarity")
    if raw_score is None:
        raw_score = data.get("predicted_rating")

    return RecommendedMovie(
        id=strawberry.ID(str(raw_id)),
        title=movie_data.get("title"),
        year=_safe_int(movie_data.get("year")),
        runtime=_safe_int(movie_data.get("runtime")),
        genres=list(movie_data.get("genres") or []),
        plot=movie_data.get("plot"),
        poster=movie_data.get("poster"),
        imdb=_map_imdb(movie_data.get("imdb")),
        score=float(raw_score) if raw_score is not None else None,
    )


@strawberry.type
class Movie:
    id: strawberry.ID
    title: str
    year: Optional[int] = None
    runtime: Optional[int] = None
    genres: list[str] = strawberry.field(default_factory=list)
    plot: Optional[str] = None
    fullplot: Optional[str] = None
    cast: list[str] = strawberry.field(default_factory=list)
    directors: list[str] = strawberry.field(default_factory=list)
    writers: list[str] = strawberry.field(default_factory=list)
    languages: list[str] = strawberry.field(default_factory=list)
    countries: list[str] = strawberry.field(default_factory=list)
    rated: Optional[str] = None
    released: Optional[str] = None
    poster: Optional[str] = None
    imdb: Optional[ImdbInfo] = None

    @strawberry.field
    async def reviews(
        self,
        info: strawberry.Info,
        page: int = 1,
        limit: int = 10,
    ) -> Optional[PaginatedReviews]:
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{REVIEWS_SERVICE_URL}/reviews/movie/{self.id}",
            "reviews-service",
            params={"page": page, "limit": limit},
        )
        return PaginatedReviews(
            items=[_map_review(item) for item in data.get("items", [])],
            total=int(data.get("total", 0)),
            page=int(data.get("page", page)),
            limit=int(data.get("limit", limit)),
        )

    @strawberry.field
    async def similar_movies(
        self,
        info: strawberry.Info,
        limit: int = 10,
    ) -> Optional[list[RecommendedMovie]]:
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{RECOMMENDATIONS_SERVICE_URL}/recommendations/movie/{self.id}",
            "recommendations-service",
            params={"limit": limit},
        )
        return [_map_recommended_movie(item) for item in data]


def _map_movie(data: dict[str, Any]) -> Movie:
    return Movie(
        id=strawberry.ID(str(data.get("_id", ""))),
        title=str(data.get("title", "")),
        year=_safe_int(data.get("year")),
        runtime=_safe_int(data.get("runtime")),
        genres=list(data.get("genres") or []),
        plot=data.get("plot"),
        fullplot=data.get("fullplot"),
        cast=list(data.get("cast") or []),
        directors=list(data.get("directors") or []),
        writers=list(data.get("writers") or []),
        languages=list(data.get("languages") or []),
        countries=list(data.get("countries") or []),
        rated=data.get("rated"),
        released=data.get("released"),
        poster=data.get("poster"),
        imdb=_map_imdb(data.get("imdb")),
    )


@strawberry.type
class PaginatedMovies:
    items: list[Movie]
    total: int
    page: int
    limit: int


@strawberry.type
class SystemStatus:
    state: str
    ready: bool
    data_cleaned: bool
    recommender_ready: bool


@strawberry.type
class CreateReviewResponse:
    accepted: bool
    message: str


@strawberry.type
class Query:
    @strawberry.field
    async def movies(
        self,
        info: strawberry.Info,
        page: int = 1,
        limit: int = 20,
        search: Optional[str] = None,
        genre: Optional[str] = None,
        year: Optional[int] = None,
    ) -> PaginatedMovies:
        http_client: httpx.AsyncClient = info.context["http_client"]
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search is not None:
            params["search"] = search
        if genre is not None:
            params["genre"] = genre
        if year is not None:
            params["year"] = year

        data = await _request_json(
            http_client,
            f"{CATALOG_SERVICE_URL}/movies",
            "catalog-service",
            params=params,
        )
        return PaginatedMovies(
            items=[_map_movie(item) for item in data.get("items", [])],
            total=int(data.get("total", 0)),
            page=int(data.get("page", page)),
            limit=int(data.get("limit", limit)),
        )

    @strawberry.field
    async def movie(self, info: strawberry.Info, id: strawberry.ID) -> Movie:
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{CATALOG_SERVICE_URL}/movies/{id}",
            "catalog-service",
        )
        return _map_movie(data)

    @strawberry.field
    async def genres(self, info: strawberry.Info) -> list[str]:
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{CATALOG_SERVICE_URL}/genres",
            "catalog-service",
        )
        return [str(genre) for genre in data]

    @strawberry.field
    async def recommendations_for_user(
        self,
        info: strawberry.Info,
        user_id: str,
        limit: int = 10,
    ) -> list[RecommendedMovie]:
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{RECOMMENDATIONS_SERVICE_URL}/recommendations/user/{user_id}",
            "recommendations-service",
            params={"limit": limit},
        )
        return [_map_recommended_movie(item) for item in data]

    @strawberry.field
    async def top_movies(
        self,
        info: strawberry.Info,
        limit: int = 10,
    ) -> list[RecommendedMovie]:
        return await self.recommendations_for_user(
            info=info,
            user_id="__global_top__",
            limit=limit,
        )

    @strawberry.field
    async def random_movie(
        self,
        info: strawberry.Info,
        genre: Optional[str] = None,
    ) -> Optional[Movie]:
        http_client: httpx.AsyncClient = info.context["http_client"]
        params: dict[str, Any] = {"page": 1, "limit": 1}
        if genre is not None:
            params["genre"] = genre

        first = await _request_json(
            http_client,
            f"{CATALOG_SERVICE_URL}/movies",
            "catalog-service",
            params=params,
        )
        total = int(first.get("total", 0))
        if total <= 0:
            return None
        if total == 1:
            items = first.get("items", [])
            return _map_movie(items[0]) if items else None

        params["page"] = random.randint(1, total)
        picked = await _request_json(
            http_client,
            f"{CATALOG_SERVICE_URL}/movies",
            "catalog-service",
            params=params,
        )
        items = picked.get("items", [])
        return _map_movie(items[0]) if items else None

    @strawberry.field
    def system_status(self, info: strawberry.Info) -> SystemStatus:
        system_state: SystemState = info.context["system_state"]
        snapshot = system_state.snapshot()
        return SystemStatus(
            state=snapshot["state"],
            ready=snapshot["ready"],
            data_cleaned=snapshot["data_cleaned"],
            recommender_ready=snapshot["recommender_ready"],
        )


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_review(
        self,
        info: strawberry.Info,
        movie_id: strawberry.ID,
        user_id: str,
        rating: int,
        comment: Optional[str] = None,
    ) -> CreateReviewResponse:
        system_state: SystemState = info.context["system_state"]
        if not system_state.ready:
            raise GraphQLError(
                "System is not ready to accept reviews yet.",
                extensions={
                    "code": "SERVICE_UNAVAILABLE",
                    "state": system_state.state,
                },
            )

        clean_movie_id = str(movie_id).strip()
        clean_user_id = user_id.strip()

        if not clean_movie_id:
            raise GraphQLError(
                "movieId is required.",
                extensions={"code": "BAD_USER_INPUT"},
            )
        if not clean_user_id:
            raise GraphQLError(
                "userId is required.",
                extensions={"code": "BAD_USER_INPUT"},
            )
        if rating < 1 or rating > 5:
            raise GraphQLError(
                "rating must be an integer between 1 and 5.",
                extensions={"code": "BAD_USER_INPUT"},
            )

        payload = {
            "movie_id": clean_movie_id,
            "user_id": clean_user_id,
            "rating": rating,
            "comment": comment,
        }

        try:
            await asyncio.to_thread(publish_review, payload)
        except Exception as exc:
            raise GraphQLError(
                "Failed to enqueue review in RabbitMQ.",
                extensions={"code": "SERVICE_UNAVAILABLE", "service": "rabbitmq"},
            ) from exc

        return CreateReviewResponse(
            accepted=True,
            message="Review queued for processing.",
        )


schema = strawberry.Schema(query=Query, mutation=Mutation)
