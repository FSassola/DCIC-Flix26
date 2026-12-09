from datetime import datetime, timezone
import re
from typing import Any, Callable, Literal, Optional

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo import ReturnDocument
from pymongo.database import Database

from app.config import Settings
from app.database import (
    audit_logs_collection,
    audit_summary_collection,
    movies_collection,
    parse_object_id,
    reviews_collection,
    system_status_collection,
)
from app.serializers import (
    AUDIT_METRIC_KEYS,
    serialize_audit_log,
    serialize_audit_summary,
    serialize_movie_compact,
    serialize_movie_context_minimal,
    serialize_review_compact,
    serialize_system_status,
    serialize_value,
)

AuditCollection = Literal["movies", "reviews"]
AuditAction = Literal[
    "deduplicated",
    "normalized",
    "purged",
    "orphan_deleted",
    "llm_imputed",
]

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_ALPHA_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_LANG_CODE_RE = re.compile(r"^[a-z]{2}(-[a-z]{2})?$")
_ENGLISH_HINT_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "is",
        "was",
        "are",
        "were",
        "it",
        "this",
        "that",
        "movie",
        "film",
        "story",
        "plot",
        "acting",
        "actors",
        "good",
        "great",
        "bad",
        "best",
        "worst",
        "love",
        "loved",
        "like",
        "liked",
        "not",
        "very",
        "really",
        "but",
        "for",
        "with",
        "you",
        "one",
        "all",
        "watch",
        "boring",
        "funny",
        "amazing",
        "terrible",
        "recommend",
        "recommended",
    }
)
_NON_ENGLISH_HINT_WORDS: frozenset[str] = frozenset(
    {
        "pelicula",
        "película",
        "muy",
        "pero",
        "porque",
        "también",
        "tambien",
        "excelente",
        "buena",
        "mala",
        "très",
        "avec",
        "pour",
        "c'est",
        "muito",
        "não",
        "nao",
        "filme",
        "obrigado",
    }
)

_MOVIE_COMPACT_PROJECTION: dict[str, int] = {
    "_id": 1,
    "title": 1,
    "year": 1,
    "runtime": 1,
    "genres": 1,
    "languages": 1,
    "rated": 1,
    "plot": 1,
}

_MOVIE_FULLPLOT_PROJECTION: dict[str, int] = {
    **_MOVIE_COMPACT_PROJECTION,
    "fullplot": 1,
}

_MOVIE_MINIMAL_PROJECTION: dict[str, int] = {
    "_id": 1,
    "title": 1,
    "genres": 1,
    "plot": 1,
    "fullplot": 1,
}

_REVIEW_COMPACT_PROJECTION: dict[str, int] = {
    "_id": 1,
    "movie_id": 1,
    "user_id": 1,
    "user_name": 1,
    "rating": 1,
    "comment": 1,
    "date": 1,
    "rating_imputed_by_llm": 1,
}


class ImdbUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Optional[float] = None
    votes: Optional[int] = None
    id: Optional[int] = None

    @field_validator("rating")
    @classmethod
    def validate_rating(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and not (0.0 <= value <= 10.0):
            raise ValueError("imdb.rating must be between 0.0 and 10.0")
        return value

    @field_validator("votes", "id")
    @classmethod
    def validate_non_negative_int(cls, value: Optional[int]) -> Optional[int]:
        if value is not None:
            if isinstance(value, bool):
                raise ValueError("imdb integer fields cannot be booleans")
            if value < 0:
                raise ValueError("imdb integer fields must be >= 0")
        return value


class MovieCuratedUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = None
    year: Optional[int] = None
    runtime: Optional[int] = None
    genres: Optional[list[str]] = None
    plot: Optional[str] = None
    fullplot: Optional[str] = None
    cast: Optional[list[str]] = None
    directors: Optional[list[str]] = None
    writers: Optional[list[str]] = None
    languages: Optional[list[str]] = None
    countries: Optional[list[str]] = None
    rated: Optional[str] = None
    released: Optional[str] = None
    poster: Optional[str] = None
    imdb: Optional[ImdbUpdate] = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("title cannot be empty")
        return cleaned

    @field_validator("year")
    @classmethod
    def validate_year(cls, value: Optional[int]) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, bool) or not (1880 <= value <= 2100):
            raise ValueError("year must be an integer between 1880 and 2100")
        return value

    @field_validator("runtime")
    @classmethod
    def validate_runtime(cls, value: Optional[int]) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, bool) or value <= 0:
            raise ValueError("runtime must be a positive integer (> 0)")
        return value

    @field_validator(
        "genres",
        "cast",
        "directors",
        "writers",
        "languages",
        "countries",
    )
    @classmethod
    def normalize_string_list(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        if value is None:
            return None
        seen: set[str] = set()
        normalized: list[str] = []
        for item in value:
            cleaned = " ".join(str(item).split())
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                normalized.append(cleaned)
        return normalized


class ReviewCuratedUpdate(BaseModel):
    """Allow-listed curated fields for reviews; user_id/movie_id are immutable."""

    model_config = ConfigDict(extra="forbid")

    rating: Optional[int] = Field(default=None)
    comment: Optional[str] = Field(default=None)
    date: Optional[str] = Field(default=None)
    rating_imputed_by_llm: Optional[bool] = Field(default=None)

    @field_validator("rating")
    @classmethod
    def validate_rating(cls, value: Optional[int]) -> Optional[int]:
        if value is None:
            raise ValueError("Curated review rating cannot be set to null; must be 1..5")
        if isinstance(value, bool) or not (1 <= value <= 5):
            raise ValueError("rating must be an integer strictly between 1 and 5")
        return value

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip()


class ReviewTranslationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_id: str
    comment: str

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("comment cannot be empty")
        return cleaned


def _parse_iso_datetime(raw: str, field_name: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{field_name} must be a non-empty ISO 8601 datetime string")
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO 8601 datetime for {field_name}: {raw!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_comparable(value: Any) -> Any:
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(microsecond=0)
    if isinstance(value, dict):
        return {k: _normalize_comparable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_comparable(item) for item in value]
    return value


def _clamp_limit(limit: Optional[int], settings: Settings) -> int:
    if limit is None:
        return settings.mcp_default_limit
    if limit < 1:
        raise ValueError("limit must be >= 1")
    return min(limit, settings.mcp_max_limit)


def _validate_page(page: int) -> int:
    if page < 1:
        raise ValueError("page must be >= 1")
    return page


def _normalize_lang(lang: str) -> str:
    if not isinstance(lang, str):
        raise ValueError("target_lang must be a string")
    normalized = lang.strip().lower()
    if not _LANG_CODE_RE.match(normalized):
        raise ValueError(
            f"Invalid language code {lang!r}; expected short ISO format like 'es', 'pt', or 'es-ar'"
        )
    return normalized


def is_useful_english_comment(comment: Any, min_chars: int = 10) -> bool:
    """Heuristically identify non-spam, useful English review comments."""
    if not isinstance(comment, str):
        return False
    text = " ".join(comment.split())
    if len(text) < min_chars:
        return False
    stripped_urls = _URL_RE.sub("", text).strip()
    if len(stripped_urls) < min_chars:
        return False

    lowered = stripped_urls.lower()
    if lowered in {"n/a", "na", "none", "null", "test", "no comment"}:
        return False

    alpha_chars = [c for c in stripped_urls if c.isalpha()]
    if len(alpha_chars) < 6:
        return False
    ascii_ratio = sum(1 for c in alpha_chars if c.isascii()) / len(alpha_chars)
    if ascii_ratio < 0.85:
        return False

    words = [w.lower() for w in _ALPHA_WORD_RE.findall(stripped_urls)]
    if len(words) < 2:
        return False

    non_english_hits = sum(1 for w in words if w in _NON_ENGLISH_HINT_WORDS)
    english_hits = sum(1 for w in words if w in _ENGLISH_HINT_WORDS)
    if non_english_hits > 0 and non_english_hits >= english_hits:
        return False
    return True


def _write_audit_entry(
    db: Database,
    *,
    collection: AuditCollection,
    document_id: str,
    action: AuditAction,
    field: str,
    before: Any,
    after: Any,
    reason: str,
    source: str,
    model: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> tuple[str, bool]:
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise ValueError("reason must be a non-empty string")
    cleaned_field = field.strip()
    if not cleaned_field:
        raise ValueError("field must be a non-empty string")
    cleaned_source = source.strip()
    if not cleaned_source:
        raise ValueError("source must be a non-empty string")

    entry: dict[str, Any] = {
        "collection": collection,
        "document_id": document_id,
        "action": action,
        "field": cleaned_field,
        "before": serialize_value(before),
        "after": serialize_value(after),
        "reason": cleaned_reason,
        "source": cleaned_source,
        "timestamp": datetime.now(timezone.utc),
    }
    if model is not None and model.strip():
        entry["model"] = model.strip()

    col = audit_logs_collection(db)
    if idempotency_key is not None and idempotency_key.strip():
        key = idempotency_key.strip()
        entry["idempotency_key"] = key
        existing = col.find_one({"idempotency_key": key}, {"_id": 1})
        if existing is not None:
            return str(existing["_id"]), False
        res = col.update_one(
            {"idempotency_key": key},
            {"$setOnInsert": entry},
            upsert=True,
        )
        if res.upserted_id is not None:
            return str(res.upserted_id), True
        doc = col.find_one({"idempotency_key": key}, {"_id": 1})
        return str(doc["_id"]), False

    inserted = col.insert_one(entry)
    return str(inserted.inserted_id), True


def _compute_curated_diff(
    existing: dict[str, Any],
    payload: dict[str, Any],
) -> tuple[dict[str, Any], list[tuple[str, Any, Any]]]:
    changed_fields: dict[str, Any] = {}
    audit_diffs: list[tuple[str, Any, Any]] = []
    for field_name, new_val in payload.items():
        old_val = existing.get(field_name)
        if _normalize_comparable(old_val) != _normalize_comparable(new_val):
            changed_fields[field_name] = new_val
            audit_diffs.append((field_name, old_val, new_val))
    return changed_fields, audit_diffs


def _validate_metric_updates(
    values: dict[str, int],
    allowed_keys: set[str],
    *,
    label: str,
    skip_zero: bool = False,
) -> dict[str, int]:
    ops: dict[str, int] = {}
    for key, val in values.items():
        if key not in allowed_keys:
            raise ValueError(f"Unknown audit metric key: {key!r}")
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValueError(f"{label} for {key} must be a non-negative int")
        if skip_zero and val == 0:
            continue
        ops[f"metrics.{key}"] = val
    return ops


def register_tools(
    mcp: Any,
    db_provider: Callable[[], Database],
    settings: Settings,
) -> None:
    """Register all bounded, typed MCP tools for DCIC-Flix26."""

    @mcp.tool()
    def get_movie_context(
        movie_id: str,
        include_fullplot: bool = False,
    ) -> dict[str, Any]:
        """Get minimal bounded movie context (title, year, genres, languages, plot) by movie_id."""
        oid = parse_object_id(movie_id, "movie_id")
        projection = (
            _MOVIE_FULLPLOT_PROJECTION if include_fullplot else _MOVIE_COMPACT_PROJECTION
        )
        doc = movies_collection(db_provider()).find_one({"_id": oid}, projection)
        if doc is None:
            return {"found": False, "movie": None}
        return {
            "found": True,
            "movie": serialize_movie_compact(
                doc,
                max_text_chars=settings.mcp_max_text_chars,
                include_fullplot=include_fullplot,
            ),
        }

    @mcp.tool()
    def search_movies_compact(
        query: Optional[str] = None,
        genre: Optional[str] = None,
        year: Optional[int] = None,
        missing_fields_only: bool = False,
        include_fullplot: bool = False,
        page: int = 1,
        limit: Optional[int] = None,
    ) -> dict[str, Any]:
        """Search movies with bounded fields and deterministic pagination."""
        page = _validate_page(page)
        clamped_limit = _clamp_limit(limit, settings)

        filters: dict[str, Any] = {}
        if query and query.strip():
            filters["title"] = {"$regex": re.escape(query.strip()), "$options": "i"}
        if genre and genre.strip():
            filters["genres"] = genre.strip()
        if year is not None:
            filters["year"] = year
        if missing_fields_only:
            filters["$or"] = [
                {"year": None},
                {"runtime": None},
                {"runtime": {"$lte": 0}},
                {"genres": {"$in": [None, []]}},
                {"genres": {"$exists": False}},
                {"plot": {"$in": [None, ""]}},
                {"plot": {"$exists": False}},
            ]

        col = movies_collection(db_provider())
        total = col.count_documents(filters)
        projection = (
            _MOVIE_FULLPLOT_PROJECTION if include_fullplot else _MOVIE_COMPACT_PROJECTION
        )
        cursor = (
            col.find(filters, projection)
            .sort([("title", 1), ("_id", 1)])
            .skip((page - 1) * clamped_limit)
            .limit(clamped_limit)
        )
        items = [
            serialize_movie_compact(
                doc,
                max_text_chars=settings.mcp_max_text_chars,
                include_fullplot=include_fullplot,
            )
            for doc in cursor
        ]
        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": clamped_limit,
        }

    @mcp.tool()
    def get_movie_reviews_compact(
        movie_id: str,
        rating_is_null: Optional[bool] = None,
        only_non_empty_comments: bool = False,
        page: int = 1,
        limit: Optional[int] = None,
    ) -> dict[str, Any]:
        """List bounded reviews for a movie ordered deterministically by date desc, _id desc."""
        oid = parse_object_id(movie_id, "movie_id")
        page = _validate_page(page)
        clamped_limit = _clamp_limit(limit, settings)

        filters: dict[str, Any] = {"movie_id": oid}
        if rating_is_null is True:
            filters["rating"] = None
        elif rating_is_null is False:
            filters["rating"] = {"$ne": None}
        if only_non_empty_comments:
            filters["comment"] = {"$type": "string", "$regex": r"\S"}

        col = reviews_collection(db_provider())
        total = col.count_documents(filters)
        cursor = (
            col.find(filters, _REVIEW_COMPACT_PROJECTION)
            .sort([("date", -1), ("_id", -1)])
            .skip((page - 1) * clamped_limit)
            .limit(clamped_limit)
        )
        items = [
            serialize_review_compact(doc, max_text_chars=settings.mcp_max_text_chars)
            for doc in cursor
        ]
        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": clamped_limit,
        }

    @mcp.tool()
    def get_reviews_for_rating_imputation(
        limit: Optional[int] = None,
        min_comment_chars: int = 10,
        english_only: bool = True,
        skip: int = 0,
    ) -> dict[str, Any]:
        """Fetch reviews with rating=null and useful comments alongside minimal movie context."""
        if skip < 0:
            raise ValueError("skip must be >= 0")
        if min_comment_chars < 1:
            raise ValueError("min_comment_chars must be >= 1")
        clamped_limit = _clamp_limit(limit, settings)

        db = db_provider()
        rev_col = reviews_collection(db)
        mov_col = movies_collection(db)

        query: dict[str, Any] = {
            "rating": None,
            "comment": {"$type": "string", "$ne": ""},
        }
        scan_cap = clamped_limit * 10
        cursor = (
            rev_col.find(query, _REVIEW_COMPACT_PROJECTION)
            .sort([("_id", 1)])
            .skip(skip)
            .limit(scan_cap)
        )

        selected_reviews: list[dict[str, Any]] = []
        scanned = 0
        for doc in cursor:
            scanned += 1
            comment = doc.get("comment") or ""
            if english_only:
                if not is_useful_english_comment(comment, min_chars=min_comment_chars):
                    continue
            elif len(" ".join(str(comment).split())) < min_comment_chars:
                continue
            selected_reviews.append(doc)
            if len(selected_reviews) >= clamped_limit:
                break

        movie_oids: list[ObjectId] = []
        seen_oids: set[ObjectId] = set()
        for rev in selected_reviews:
            mid = rev.get("movie_id")
            if isinstance(mid, ObjectId) and mid not in seen_oids:
                seen_oids.add(mid)
                movie_oids.append(mid)

        movies_by_id: dict[str, dict[str, Any]] = {}
        if movie_oids:
            for movie_doc in mov_col.find(
                {"_id": {"$in": movie_oids}}, _MOVIE_MINIMAL_PROJECTION
            ):
                movies_by_id[str(movie_doc["_id"])] = serialize_movie_context_minimal(
                    movie_doc,
                    max_text_chars=min(settings.mcp_max_text_chars, 400),
                )

        items = [
            {
                "review": serialize_review_compact(
                    rev, max_text_chars=settings.mcp_max_text_chars
                ),
                "movie": movies_by_id.get(str(rev.get("movie_id"))),
            }
            for rev in selected_reviews
        ]
        return {
            "items": items,
            "returned": len(items),
            "skip": skip,
            "next_skip": skip + scanned,
            "limit": clamped_limit,
            "has_more": scanned >= scan_cap or len(items) == clamped_limit,
        }

    @mcp.tool()
    def get_duplicate_vote_candidates(
        limit: Optional[int] = None,
    ) -> dict[str, Any]:
        """Find duplicate (movie_id, user_id) votes, excluding valid anonymous usr_0000 reviews."""
        clamped_limit = _clamp_limit(limit, settings)
        pipeline = [
            {"$match": {"user_id": {"$ne": "usr_0000"}}},
            {
                "$group": {
                    "_id": {"movie_id": "$movie_id", "user_id": "$user_id"},
                    "count": {"$sum": 1},
                    "review_ids": {"$push": "$_id"},
                }
            },
            {"$match": {"count": {"$gt": 1}}},
            {"$sort": {"_id.movie_id": 1, "_id.user_id": 1}},
            {"$limit": clamped_limit},
        ]
        raw_groups = list(reviews_collection(db_provider()).aggregate(pipeline))
        items = [
            {
                "movie_id": serialize_value(group["_id"]["movie_id"]),
                "user_id": group["_id"]["user_id"],
                "count": int(group["count"]),
                "review_ids": [serialize_value(rid) for rid in group["review_ids"]],
            }
            for group in raw_groups
        ]
        return {
            "items": items,
            "returned": len(items),
            "limit": clamped_limit,
            "excluded_anonymous_user_id": "usr_0000",
        }

    @mcp.tool()
    def update_movie_curated_fields(
        movie_id: str,
        updates: MovieCuratedUpdate,
        reason: str,
        source: str = "clean-agent",
        model: Optional[str] = None,
        write_audit_log: bool = True,
    ) -> dict[str, Any]:
        """Safely and idempotently update allow-listed curated fields on a movie document."""
        if not reason.strip():
            raise ValueError("reason must be a non-empty string")
        oid = parse_object_id(movie_id, "movie_id")
        db = db_provider()
        col = movies_collection(db)

        existing = col.find_one({"_id": oid})
        if existing is None:
            raise ValueError(f"Movie not found: {movie_id}")

        raw_payload = updates.model_dump(exclude_unset=True)
        if not raw_payload:
            raise ValueError("updates must include at least one curated field")

        if "released" in raw_payload and raw_payload["released"] is not None:
            raw_payload["released"] = _parse_iso_datetime(
                raw_payload["released"], "released"
            )
        if "imdb" in raw_payload and isinstance(raw_payload["imdb"], dict):
            merged_imdb = dict(existing.get("imdb") or {})
            merged_imdb.update(raw_payload["imdb"])
            raw_payload["imdb"] = merged_imdb

        changed_fields, audit_diffs = _compute_curated_diff(existing, raw_payload)

        if not changed_fields:
            return {
                "status": "unchanged",
                "movie_id": str(oid),
                "updated_fields": [],
                "audit_log_ids": [],
            }

        col.update_one({"_id": oid}, {"$set": changed_fields})
        audit_log_ids: list[str] = []
        if write_audit_log:
            for field_name, old_val, new_val in audit_diffs:
                log_id, _ = _write_audit_entry(
                    db,
                    collection="movies",
                    document_id=str(oid),
                    action="normalized",
                    field=field_name,
                    before=old_val,
                    after=new_val,
                    reason=reason,
                    source=source,
                    model=model,
                )
                audit_log_ids.append(log_id)

        return {
            "status": "updated",
            "movie_id": str(oid),
            "updated_fields": list(changed_fields.keys()),
            "audit_log_ids": audit_log_ids,
        }

    @mcp.tool()
    def update_review_curated_fields(
        review_id: str,
        updates: ReviewCuratedUpdate,
        reason: str,
        source: str = "clean-agent",
        model: Optional[str] = None,
        write_audit_log: bool = True,
    ) -> dict[str, Any]:
        """Safely and idempotently update curated review fields without altering usr_0000 identity."""
        if not reason.strip():
            raise ValueError("reason must be a non-empty string")
        oid = parse_object_id(review_id, "review_id")
        db = db_provider()
        col = reviews_collection(db)

        existing = col.find_one({"_id": oid})
        if existing is None:
            raise ValueError(f"Review not found: {review_id}")

        raw_payload = updates.model_dump(exclude_unset=True)
        if not raw_payload:
            raise ValueError("updates must include at least one curated field")

        if "date" in raw_payload and raw_payload["date"] is not None:
            raw_payload["date"] = _parse_iso_datetime(raw_payload["date"], "date")

        changed_fields, audit_diffs = _compute_curated_diff(existing, raw_payload)

        is_anonymous = existing.get("user_id") == "usr_0000"
        if not changed_fields:
            return {
                "status": "unchanged",
                "review_id": str(oid),
                "is_anonymous_visitor": is_anonymous,
                "updated_fields": [],
                "audit_log_ids": [],
            }

        col.update_one({"_id": oid}, {"$set": changed_fields})
        imputed = bool(
            changed_fields.get(
                "rating_imputed_by_llm",
                existing.get("rating_imputed_by_llm", False),
            )
        )
        audit_log_ids: list[str] = []
        if write_audit_log:
            rating_changed = "rating" in changed_fields
            for field_name, old_val, new_val in audit_diffs:
                if field_name == "rating_imputed_by_llm" and rating_changed and imputed:
                    continue
                action: AuditAction = (
                    "llm_imputed" if field_name == "rating" and imputed else "normalized"
                )
                log_id, _ = _write_audit_entry(
                    db,
                    collection="reviews",
                    document_id=str(oid),
                    action=action,
                    field=field_name,
                    before=old_val,
                    after=new_val,
                    reason=reason,
                    source=source,
                    model=model,
                )
                audit_log_ids.append(log_id)

        return {
            "status": "updated",
            "review_id": str(oid),
            "is_anonymous_visitor": is_anonymous,
            "updated_fields": list(changed_fields.keys()),
            "audit_log_ids": audit_log_ids,
        }

    @mcp.tool()
    def record_audit_event(
        collection: AuditCollection,
        document_id: str,
        action: AuditAction,
        field: str,
        before: Any,
        after: Any,
        reason: str,
        source: str = "clean-agent",
        model: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> dict[str, Any]:
        """Record an audit log event with before/after values, reason, source, and model."""
        if not document_id.strip():
            raise ValueError("document_id must be a non-empty string")
        log_id, created = _write_audit_entry(
            db_provider(),
            collection=collection,
            document_id=document_id.strip(),
            action=action,
            field=field,
            before=before,
            after=after,
            reason=reason,
            source=source,
            model=model,
            idempotency_key=idempotency_key,
        )
        return {
            "_id": log_id,
            "created": created,
        }

    @mcp.tool()
    def query_audit_logs(
        collection: Optional[AuditCollection] = None,
        action: Optional[AuditAction] = None,
        field: Optional[str] = None,
        document_id: Optional[str] = None,
        source: Optional[str] = None,
        model: Optional[str] = None,
        page: int = 1,
        limit: Optional[int] = None,
    ) -> dict[str, Any]:
        """Query audit_logs ordered deterministically by timestamp desc, _id desc."""
        page = _validate_page(page)
        clamped_limit = _clamp_limit(limit, settings)

        filters: dict[str, Any] = {}
        if collection is not None:
            filters["collection"] = collection
        if action is not None:
            filters["action"] = action
        if field and field.strip():
            filters["field"] = field.strip()
        if document_id and document_id.strip():
            filters["document_id"] = document_id.strip()
        if source and source.strip():
            filters["source"] = source.strip()
        if model and model.strip():
            filters["model"] = model.strip()

        col = audit_logs_collection(db_provider())
        total = col.count_documents(filters)
        cursor = (
            col.find(filters)
            .sort([("timestamp", -1), ("_id", -1)])
            .skip((page - 1) * clamped_limit)
            .limit(clamped_limit)
        )
        items = [serialize_audit_log(doc) for doc in cursor]
        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": clamped_limit,
        }

    @mcp.tool()
    def get_audit_summary() -> dict[str, Any]:
        """Return aggregated /audit metrics from audit_summary ('latest')."""
        doc = audit_summary_collection(db_provider()).find_one({"_id": "latest"})
        return serialize_audit_summary(doc)

    @mcp.tool()
    def update_audit_summary(
        increments: Optional[dict[str, int]] = None,
        set_metrics: Optional[dict[str, int]] = None,
        started_at: Optional[str] = None,
        finished_at: Optional[str] = None,
    ) -> dict[str, Any]:
        """Update or increment aggregated /audit metrics on audit_summary ('latest')."""
        allowed_keys = set(AUDIT_METRIC_KEYS)
        inc_ops = (
            _validate_metric_updates(
                increments, allowed_keys, label="Increment", skip_zero=True
            )
            if increments
            else {}
        )
        set_ops: dict[str, Any] = (
            _validate_metric_updates(
                set_metrics, allowed_keys, label="Metric value"
            )
            if set_metrics
            else {}
        )

        overlap = set((increments or {}).keys()) & set((set_metrics or {}).keys())
        if overlap:
            raise ValueError(
                f"Cannot both increment and set the same metrics in one call: {sorted(overlap)}"
            )

        if started_at is not None:
            set_ops["started_at"] = _parse_iso_datetime(started_at, "started_at")
        if finished_at is not None:
            set_ops["finished_at"] = _parse_iso_datetime(finished_at, "finished_at")

        update_doc: dict[str, Any] = {}
        if inc_ops:
            update_doc["$inc"] = inc_ops
        if set_ops:
            update_doc["$set"] = set_ops

        col = audit_summary_collection(db_provider())
        if not update_doc:
            return serialize_audit_summary(col.find_one({"_id": "latest"}))

        updated = col.find_one_and_update(
            {"_id": "latest"},
            update_doc,
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return serialize_audit_summary(updated)

    @mcp.tool()
    def get_system_status() -> dict[str, Any]:
        """Read global system lifecycle state from system_status ('global')."""
        doc = system_status_collection(db_provider()).find_one({"_id": "global"})
        return serialize_system_status(doc)

    @mcp.tool()
    def get_movie_translation_bundle(
        movie_id: str,
        target_lang: str,
        review_limit: int = 20,
    ) -> dict[str, Any]:
        """Fetch full movie synopses, recent reviews, and cached translations for target_lang."""
        oid = parse_object_id(movie_id, "movie_id")
        lang = _normalize_lang(target_lang)
        clamped_limit = _clamp_limit(review_limit, settings)

        db = db_provider()
        movie_doc = movies_collection(db).find_one(
            {"_id": oid},
            {
                "_id": 1,
                "title": 1,
                "plot": 1,
                "fullplot": 1,
                f"translations.{lang}": 1,
            },
        )
        if movie_doc is None:
            return {"found": False, "movie": None, "reviews": []}

        movie_translations = movie_doc.get("translations")
        lang_movie_tr = (
            movie_translations.get(lang)
            if isinstance(movie_translations, dict)
            else None
        )
        translated_plot = (
            lang_movie_tr.get("plot")
            if isinstance(lang_movie_tr, dict)
            and isinstance(lang_movie_tr.get("plot"), str)
            else None
        )
        translated_fullplot = (
            lang_movie_tr.get("fullplot")
            if isinstance(lang_movie_tr, dict)
            and isinstance(lang_movie_tr.get("fullplot"), str)
            else None
        )

        review_cursor = (
            reviews_collection(db)
            .find(
                {
                    "movie_id": oid,
                    "comment": {"$type": "string", "$regex": r"\S"},
                },
                {
                    "_id": 1,
                    "comment": 1,
                    f"translations.{lang}": 1,
                },
            )
            .sort([("date", -1), ("_id", -1)])
            .limit(clamped_limit)
        )

        reviews_bundle: list[dict[str, Any]] = []
        for rev_doc in review_cursor:
            rev_translations = rev_doc.get("translations")
            translated_comment = (
                rev_translations.get(lang)
                if isinstance(rev_translations, dict)
                else None
            )
            reviews_bundle.append(
                {
                    "review_id": str(rev_doc["_id"]),
                    "original_comment": rev_doc.get("comment") or "",
                    "translated_comment": (
                        translated_comment
                        if isinstance(translated_comment, str)
                        else None
                    ),
                }
            )

        return {
            "found": True,
            "lang": lang,
            "movie": {
                "movie_id": str(movie_doc["_id"]),
                "title": movie_doc.get("title") or "",
                "original_plot": movie_doc.get("plot") or "",
                "original_fullplot": movie_doc.get("fullplot") or "",
                "translated_plot": translated_plot,
                "translated_fullplot": translated_fullplot,
            },
            "reviews": reviews_bundle,
        }

    @mcp.tool()
    def save_movie_translations(
        movie_id: str,
        target_lang: str,
        plot: Optional[str] = None,
        fullplot: Optional[str] = None,
        review_translations: Optional[list[ReviewTranslationInput]] = None,
    ) -> dict[str, Any]:
        """Persist translated movie synopses and review comments in MongoDB translation cache."""
        oid = parse_object_id(movie_id, "movie_id")
        lang = _normalize_lang(target_lang)
        db = db_provider()

        movie_set: dict[str, str] = {}
        if plot is not None and plot.strip():
            movie_set[f"translations.{lang}.plot"] = plot.strip()
        if fullplot is not None and fullplot.strip():
            movie_set[f"translations.{lang}.fullplot"] = fullplot.strip()

        movie_updated = False
        if movie_set:
            res = movies_collection(db).update_one(
                {"_id": oid},
                {"$set": movie_set},
            )
            movie_updated = res.matched_count > 0

        reviews_updated = 0
        if review_translations:
            rev_col = reviews_collection(db)
            for item in review_translations:
                rev_oid = parse_object_id(item.review_id, "review_id")
                res = rev_col.update_one(
                    {"_id": rev_oid, "movie_id": oid},
                    {"$set": {f"translations.{lang}": item.comment}},
                )
                if res.matched_count > 0:
                    reviews_updated += 1

        return {
            "movie_id": str(oid),
            "lang": lang,
            "movie_updated": movie_updated,
            "reviews_updated": reviews_updated,
        }
