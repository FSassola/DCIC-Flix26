from datetime import datetime, timezone
import math
from typing import Any, Optional

from bson import ObjectId

AUDIT_METRIC_KEYS: tuple[str, ...] = (
    "movies_deduplicated",
    "years_normalized",
    "runtimes_normalized",
    "genres_normalized",
    "imdb_ratings_fixed",
    "titles_trimmed",
    "spam_reviews_purged",
    "out_of_range_ratings_fixed",
    "dates_normalized",
    "orphan_reviews_deleted",
    "duplicate_votes_resolved",
    "ratings_imputed_by_llm",
)


def serialize_value(value: Any) -> Any:
    """Recursively convert MongoDB values to JSON-safe primitives."""
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, list):
        return [serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): serialize_value(v) for k, v in value.items()}
    return value


def truncate_text(text: Any, max_chars: int) -> Optional[str]:
    """Normalize whitespace slightly and bound text length to limit token usage."""
    if text is None:
        return None
    if not isinstance(text, str):
        text = str(text)
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 3)].rstrip() + "..."


def serialize_movie_compact(
    doc: dict[str, Any],
    *,
    max_text_chars: int = 600,
    include_fullplot: bool = False,
) -> dict[str, Any]:
    """Return bounded movie context omitting bulky arrays and metadata."""
    result: dict[str, Any] = {
        "_id": serialize_value(doc.get("_id")),
        "title": doc.get("title"),
        "year": serialize_value(doc.get("year")),
        "runtime": serialize_value(doc.get("runtime")),
        "genres": serialize_value(doc.get("genres") or []),
        "languages": serialize_value(doc.get("languages") or []),
        "rated": doc.get("rated"),
        "plot": truncate_text(doc.get("plot"), max_text_chars),
    }
    if include_fullplot:
        result["fullplot"] = truncate_text(doc.get("fullplot"), max_text_chars)
    return result


def serialize_movie_context_minimal(
    doc: dict[str, Any],
    *,
    max_text_chars: int = 400,
) -> dict[str, Any]:
    """Return minimal movie reference context (title, genres, plot) for review imputation."""
    return {
        "_id": serialize_value(doc.get("_id")),
        "title": doc.get("title"),
        "genres": serialize_value(doc.get("genres") or []),
        "plot": truncate_text(doc.get("plot") or doc.get("fullplot"), max_text_chars),
    }


def serialize_review_compact(
    doc: dict[str, Any],
    *,
    max_text_chars: int = 600,
) -> dict[str, Any]:
    """Return bounded review fields without PII like user_email."""
    return {
        "_id": serialize_value(doc.get("_id")),
        "movie_id": serialize_value(doc.get("movie_id")),
        "user_id": doc.get("user_id"),
        "user_name": doc.get("user_name"),
        "rating": serialize_value(doc.get("rating")),
        "comment": truncate_text(doc.get("comment"), max_text_chars),
        "date": serialize_value(doc.get("date")),
        "rating_imputed_by_llm": bool(doc.get("rating_imputed_by_llm", False)),
    }


def serialize_audit_log(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize an audit_logs document preserving _id and optional model/source."""
    out: dict[str, Any] = {
        "_id": serialize_value(doc.get("_id")),
        "collection": doc.get("collection"),
        "document_id": serialize_value(doc.get("document_id")),
        "action": doc.get("action"),
        "field": doc.get("field"),
        "before": serialize_value(doc.get("before")),
        "after": serialize_value(doc.get("after")),
        "reason": doc.get("reason"),
        "timestamp": serialize_value(doc.get("timestamp")),
    }
    if doc.get("source") is not None:
        out["source"] = doc.get("source")
    if doc.get("model") is not None:
        out["model"] = doc.get("model")
    return out


def serialize_audit_summary(doc: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Serialize audit_summary ('latest'), returning zeroed metric defaults if missing."""
    raw_metrics = (doc or {}).get("metrics") or {}
    metrics = {key: int(raw_metrics.get(key, 0) or 0) for key in AUDIT_METRIC_KEYS}
    return {
        "_id": (doc or {}).get("_id", "latest"),
        "started_at": serialize_value((doc or {}).get("started_at")),
        "finished_at": serialize_value((doc or {}).get("finished_at")),
        "metrics": metrics,
    }


def serialize_system_status(doc: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Serialize system_status ('global') safely."""
    if not doc:
        return {
            "_id": "global",
            "state": "CLEANING",
            "cleaned": False,
            "recommender_ready": False,
            "updated_at": None,
        }
    return {
        "_id": doc.get("_id", "global"),
        "state": doc.get("state"),
        "cleaned": bool(doc.get("cleaned", False)),
        "recommender_ready": bool(doc.get("recommender_ready", False)),
        "updated_at": serialize_value(doc.get("updated_at")),
    }
