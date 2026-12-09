import asyncio
import random
from typing import Any, Optional

import httpx
import strawberry
from graphql import GraphQLError
from strawberry.scalars import JSON

from app.config import (
    CATALOG_SERVICE_URL,
    CLEAN_AGENT_URL,
    RECOMMENDATIONS_SERVICE_URL,
    REVIEWS_SERVICE_URL,
    TRANSLATE_AGENT_URL,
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


async def _post_json(
    http_client: httpx.AsyncClient,
    url: str,
    service_name: str,
    payload: dict[str, Any],
    *,
    return_none_on_404: bool = False,
    timeout: float = 60.0,
) -> Optional[Any]:
    try:
        response = await http_client.post(url, json=payload, timeout=timeout)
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

    if response.status_code == 404 and return_none_on_404:
        return None

    if response.status_code >= 400:
        detail = None
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = body.get("detail") or body.get("message")
                if isinstance(detail, list):
                    detail = "; ".join(
                        str(err.get("msg") or err) if isinstance(err, dict) else str(err)
                        for err in detail
                    )
        except Exception:
            pass

        if response.status_code in (400, 422):
            raise GraphQLError(
                detail or f"Invalid request to {service_name}.",
                extensions={
                    "code": "BAD_USER_INPUT",
                    "status": response.status_code,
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
class UserProfile:
    user_id: str
    user_name: Optional[str] = None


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


def _opt_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _opt_float(value: Any) -> Optional[float]:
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
        rating=_opt_float(data.get("rating")),
        votes=_opt_int(data.get("votes")),
        id=_opt_int(data.get("id")),
    )


def _map_review(data: dict[str, Any]) -> Review:
    return Review(
        id=strawberry.ID(str(data.get("_id", ""))),
        movie_id=strawberry.ID(str(data.get("movie_id", ""))),
        user_id=str(data.get("user_id", "")),
        user_name=data.get("user_name"),
        rating=_opt_int(data.get("rating")) or 0,
        comment=data.get("comment"),
        date=data.get("date"),
        rating_imputed_by_llm=bool(data.get("rating_imputed_by_llm", False)),
    )


def _map_recommended_movie(data: dict[str, Any]) -> RecommendedMovie:
    return RecommendedMovie(
        id=strawberry.ID(str(data.get("_id", ""))),
        title=data.get("title"),
        year=_opt_int(data.get("year")),
        runtime=_opt_int(data.get("runtime")),
        genres=list(data.get("genres") or []),
        plot=data.get("plot"),
        poster=data.get("poster"),
        imdb=_map_imdb(data.get("imdb")),
        score=_opt_float(data.get("score")),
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
        year=_opt_int(data.get("year")),
        runtime=_opt_int(data.get("runtime")),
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
class TranslatedReview:
    id: str
    comment: str


@strawberry.type
class MovieTranslation:
    movie_id: str
    lang: str
    cached: bool
    plot: Optional[str] = None
    fullplot: Optional[str] = None
    reviews: list[TranslatedReview] = strawberry.field(default_factory=list)


def _map_movie_translation(data: dict[str, Any]) -> MovieTranslation:
    raw_reviews = data.get("reviews") or []
    return MovieTranslation(
        movie_id=str(data.get("movie_id", "")),
        lang=str(data.get("lang", "")),
        cached=bool(data.get("cached", False)),
        plot=data.get("plot"),
        fullplot=data.get("fullplot"),
        reviews=[
            TranslatedReview(
                id=str(item.get("_id", "")),
                comment=str(item.get("comment", "")),
            )
            for item in raw_reviews
            if isinstance(item, dict)
        ],
    )


@strawberry.type
class AuditMetrics:
    movies_deduplicated: int = 0
    years_normalized: int = 0
    runtimes_normalized: int = 0
    genres_normalized: int = 0
    imdb_ratings_fixed: int = 0
    titles_trimmed: int = 0
    spam_reviews_purged: int = 0
    out_of_range_ratings_fixed: int = 0
    dates_normalized: int = 0
    orphan_reviews_deleted: int = 0
    duplicate_votes_resolved: int = 0
    ratings_imputed_by_llm: int = 0


@strawberry.type
class AuditSummary:
    id: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    metrics: AuditMetrics = strawberry.field(default_factory=AuditMetrics)


@strawberry.type
class AuditLog:
    id: strawberry.ID
    collection: str
    document_id: str
    action: str
    field: str
    before: Optional[JSON] = None
    after: Optional[JSON] = None
    reason: str = ""
    source: Optional[str] = None
    model: Optional[str] = None
    timestamp: Optional[str] = None


@strawberry.type
class PaginatedAuditLogs:
    items: list[AuditLog]
    total: int
    page: int
    limit: int


def _map_audit_summary(data: dict[str, Any]) -> AuditSummary:
    raw_metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    return AuditSummary(
        id=str(data.get("_id", "latest")),
        started_at=data.get("started_at"),
        finished_at=data.get("finished_at"),
        metrics=AuditMetrics(
            movies_deduplicated=int(raw_metrics.get("movies_deduplicated", 0)),
            years_normalized=int(raw_metrics.get("years_normalized", 0)),
            runtimes_normalized=int(raw_metrics.get("runtimes_normalized", 0)),
            genres_normalized=int(raw_metrics.get("genres_normalized", 0)),
            imdb_ratings_fixed=int(raw_metrics.get("imdb_ratings_fixed", 0)),
            titles_trimmed=int(raw_metrics.get("titles_trimmed", 0)),
            spam_reviews_purged=int(raw_metrics.get("spam_reviews_purged", 0)),
            out_of_range_ratings_fixed=int(raw_metrics.get("out_of_range_ratings_fixed", 0)),
            dates_normalized=int(raw_metrics.get("dates_normalized", 0)),
            orphan_reviews_deleted=int(raw_metrics.get("orphan_reviews_deleted", 0)),
            duplicate_votes_resolved=int(raw_metrics.get("duplicate_votes_resolved", 0)),
            ratings_imputed_by_llm=int(raw_metrics.get("ratings_imputed_by_llm", 0)),
        ),
    )


def _map_audit_log(data: dict[str, Any]) -> AuditLog:
    return AuditLog(
        id=strawberry.ID(str(data.get("_id", ""))),
        collection=str(data.get("collection", "")),
        document_id=str(data.get("document_id", "")),
        action=str(data.get("action", "")),
        field=str(data.get("field", "")),
        before=data.get("before"),
        after=data.get("after"),
        reason=str(data.get("reason", "")),
        source=data.get("source"),
        model=data.get("model"),
        timestamp=data.get("timestamp"),
    )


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
    async def user_profile(
        self,
        info: strawberry.Info,
        user_id: str,
    ) -> UserProfile:
        clean_user_id = user_id.strip()
        if not clean_user_id:
            raise GraphQLError(
                "userId is required.",
                extensions={"code": "BAD_USER_INPUT"},
            )
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{REVIEWS_SERVICE_URL}/users/{clean_user_id}",
            "reviews-service",
        )
        return UserProfile(
            user_id=str(data.get("user_id", clean_user_id)),
            user_name=data.get("user_name"),
        )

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

    @strawberry.field
    async def translate_movie(
        self,
        info: strawberry.Info,
        movie_id: str,
        target_lang: str,
        review_limit: int = 20,
    ) -> Optional[MovieTranslation]:
        system_state: SystemState = info.context["system_state"]
        snapshot = system_state.snapshot()
        if not snapshot["data_cleaned"]:
            raise GraphQLError(
                "Translation is temporarily disabled while data cleaning is in progress.",
                extensions={
                    "code": "SERVICE_UNAVAILABLE",
                    "state": snapshot["state"],
                },
            )

        clean_movie_id = movie_id.strip()
        clean_lang = target_lang.strip()
        if not clean_movie_id:
            raise GraphQLError(
                "movieId is required.",
                extensions={"code": "BAD_USER_INPUT"},
            )
        if not clean_lang:
            raise GraphQLError(
                "targetLang is required.",
                extensions={"code": "BAD_USER_INPUT"},
            )

        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _post_json(
            http_client,
            f"{TRANSLATE_AGENT_URL}/translate/movie/{clean_movie_id}",
            "translate-agent",
            payload={
                "target_lang": clean_lang,
                "review_limit": review_limit,
            },
            return_none_on_404=True,
        )
        if data is None:
            return None
        return _map_movie_translation(data)

    @strawberry.field
    async def audit_summary(self, info: strawberry.Info) -> AuditSummary:
        http_client: httpx.AsyncClient = info.context["http_client"]
        data = await _request_json(
            http_client,
            f"{CLEAN_AGENT_URL}/audit/summary",
            "clean-agent",
        )
        return _map_audit_summary(data)

    @strawberry.field
    async def audit_logs(
        self,
        info: strawberry.Info,
        collection: Optional[str] = None,
        action: Optional[str] = None,
        field: Optional[str] = None,
        document_id: Optional[str] = None,
        source: Optional[str] = None,
        model: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
    ) -> PaginatedAuditLogs:
        http_client: httpx.AsyncClient = info.context["http_client"]
        params: dict[str, Any] = {"page": page, "limit": limit}
        if collection is not None:
            params["collection"] = collection
        if action is not None:
            params["action"] = action
        if field is not None:
            params["field"] = field
        if document_id is not None:
            params["document_id"] = document_id
        if source is not None:
            params["source"] = source
        if model is not None:
            params["model"] = model

        data = await _request_json(
            http_client,
            f"{CLEAN_AGENT_URL}/audit/logs",
            "clean-agent",
            params=params,
        )
        return PaginatedAuditLogs(
            items=[_map_audit_log(item) for item in data.get("items", [])],
            total=int(data.get("total", 0)),
            page=int(data.get("page", page)),
            limit=int(data.get("limit", limit)),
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
