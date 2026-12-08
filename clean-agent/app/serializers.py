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


def serialize_audit_log(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize an audit_logs document preserving _id as str."""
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


def serialize_system_status(
    doc: Optional[dict[str, Any]],
    *,
    cleaning_in_progress: bool = False,
    last_error: Optional[str] = None,
) -> dict[str, Any]:
    """Serialize system_status ('global') alongside runtime progress metadata."""
    base = (
        {
            "_id": doc.get("_id", "global"),
            "state": doc.get("state", "CLEANING"),
            "cleaned": bool(doc.get("cleaned", False)),
            "recommender_ready": bool(doc.get("recommender_ready", False)),
            "updated_at": serialize_value(doc.get("updated_at")),
        }
        if doc
        else {
            "_id": "global",
            "state": "CLEANING",
            "cleaned": False,
            "recommender_ready": False,
            "updated_at": None,
        }
    )
    base["cleaning_in_progress"] = cleaning_in_progress
    if last_error is not None:
        base["last_error"] = last_error
    return base
