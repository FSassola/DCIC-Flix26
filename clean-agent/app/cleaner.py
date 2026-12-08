import asyncio
from datetime import datetime, timezone
import logging
import math
import re
from typing import Any, Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import DeleteOne, UpdateOne
from pymongo.database import Database

from app.config import Settings
from app.database import (
    audit_logs_collection,
    audit_summary_collection,
    ensure_indexes,
    movies_collection,
    reviews_collection,
    system_status_collection,
)
from app.llm import LLMImputationClient
from app.mcp_client import MCPClient
from app.messaging import publish_data_cleaned
from app.serializers import AUDIT_METRIC_KEYS, serialize_value

logger = logging.getLogger(__name__)

_YEAR_RE = re.compile(r"\b(18[89]\d|19\d\d|20\d\d|2100)\b")
_INT_RE = re.compile(r"-?\d+")
_FLOAT_RE = re.compile(r"-?\d+(?:\.\d+)?")
_GENRE_SPLIT_RE = re.compile(r"[,|/;]+")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)

_SPAM_EXACT_TOKENS: frozenset[str] = frozenset(
    {
        "...",
        "..",
        ".",
        "none",
        "null",
        "n/a",
        "na",
        "test",
        "testing",
        "spam",
        "asdf",
        "qwerty",
        "-",
        "--",
        "---",
        "???",
        "!!!",
    }
)

_AUDIT_BATCH_SIZE = 500
_WRITE_BATCH_SIZE = 1000


class CleaningRuntimeState:
    def __init__(self) -> None:
        self.cleaning_in_progress: bool = False
        self.last_error: Optional[str] = None


def _empty_metrics() -> dict[str, int]:
    return {key: 0 for key in AUDIT_METRIC_KEYS}


def _normalize_title(raw_title: Any) -> str:
    if raw_title is None:
        return ""
    return " ".join(str(raw_title).split())


def parse_released_date(raw: Any) -> Optional[datetime]:
    """Parse released/review dates into UTC-aware datetime or return None."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and (math.isnan(raw) or math.isinf(raw)):
            return None
        ts = raw / 1000.0 if abs(raw) > 1e11 else float(raw)
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (ValueError, OSError, OverflowError):
            return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        try:
            dt = datetime.fromisoformat(iso_candidate)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
        for fmt in (
            "%Y-%m-%d",
            "%Y/%m/%d",
            "%d-%m-%Y",
            "%d/%m/%Y",
            "%d %b %Y",
            "%b %d, %Y",
            "%B %d, %Y",
        ):
            try:
                return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


def normalize_year(raw_year: Any, released_dt: Optional[datetime]) -> Optional[int]:
    """Extract valid movie year (1880..2100) from raw value or rescue from released."""
    if isinstance(raw_year, int) and not isinstance(raw_year, bool):
        if 1880 <= raw_year <= 2100:
            return raw_year
    elif isinstance(raw_year, float) and not math.isnan(raw_year) and not math.isinf(raw_year):
        candidate = int(round(raw_year))
        if 1880 <= candidate <= 2100:
            return candidate
    elif isinstance(raw_year, str):
        match = _YEAR_RE.search(raw_year.strip())
        if match:
            return int(match.group(1))

    if released_dt is not None and 1880 <= released_dt.year <= 2100:
        return released_dt.year
    return None


def normalize_runtime(raw_runtime: Any) -> Optional[int]:
    """Normalize runtime to positive integer minutes (> 0) or None."""
    if isinstance(raw_runtime, bool) or raw_runtime is None:
        return None
    if isinstance(raw_runtime, int):
        return raw_runtime if raw_runtime > 0 else None
    if isinstance(raw_runtime, float):
        if math.isnan(raw_runtime) or math.isinf(raw_runtime):
            return None
        val = int(round(raw_runtime))
        return val if val > 0 else None
    if isinstance(raw_runtime, str):
        match = _INT_RE.search(raw_runtime.strip())
        if match:
            val = int(match.group(0))
            return val if val > 0 else None
    return None


def normalize_genres(raw_genres: Any) -> list[str]:
    """Normalize delimited string or dirty list into deduplicated list of strings."""
    if raw_genres is None:
        return []
    tokens: list[str] = []
    items = [raw_genres] if isinstance(raw_genres, str) else list(raw_genres) if isinstance(raw_genres, (list, tuple)) else []
    for item in items:
        if item is None:
            continue
        for part in _GENRE_SPLIT_RE.split(str(item)):
            cleaned = " ".join(part.split())
            if cleaned:
                tokens.append(cleaned)
    seen: set[str] = set()
    result: list[str] = []
    for token in tokens:
        if token not in seen:
            seen.add(token)
            result.append(token)
    return result


def _parse_optional_float(raw: Any, *, min_val: float, max_val: float) -> Optional[float]:
    if raw is None or isinstance(raw, bool):
        return None
    val: Optional[float] = None
    if isinstance(raw, (int, float)):
        if not (isinstance(raw, float) and (math.isnan(raw) or math.isinf(raw))):
            val = float(raw)
    elif isinstance(raw, str):
        match = _FLOAT_RE.search(raw.strip())
        if match:
            val = float(match.group(0))
    if val is None or val < min_val or val > max_val:
        return None
    return val


def _parse_optional_nonneg_int(raw: Any) -> Optional[int]:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float):
        if math.isnan(raw) or math.isinf(raw):
            return None
        val = int(round(raw))
        return val if val >= 0 else None
    if isinstance(raw, str):
        cleaned = raw.replace(",", "").strip()
        match = _INT_RE.search(cleaned)
        if match:
            val = int(match.group(0))
            return val if val >= 0 else None
    return None


def normalize_imdb(raw_imdb: Any) -> dict[str, Optional[Any]]:
    if not isinstance(raw_imdb, dict):
        return {"rating": None, "votes": None, "id": None}
    return {
        "rating": _parse_optional_float(raw_imdb.get("rating"), min_val=0.0, max_val=10.0),
        "votes": _parse_optional_nonneg_int(raw_imdb.get("votes")),
        "id": _parse_optional_nonneg_int(raw_imdb.get("id")),
    }


def _imdb_differs(raw_imdb: Any, norm_imdb: dict[str, Any]) -> bool:
    if not isinstance(raw_imdb, dict):
        return True
    if set(raw_imdb.keys()) != {"rating", "votes", "id"}:
        return True
    for key in ("rating", "votes", "id"):
        old_v = raw_imdb.get(key)
        new_v = norm_imdb.get(key)
        if isinstance(old_v, float) and (math.isnan(old_v) or math.isinf(old_v)):
            return True
        if type(old_v) is not type(new_v) and not (old_v is None and new_v is None):
            return True
        if old_v != new_v:
            return True
    return False


def _movie_richness_score(doc: dict[str, Any]) -> tuple[int, ObjectId]:
    score = 0
    for field in ("plot", "fullplot", "poster", "runtime", "released", "rated"):
        if doc.get(field):
            score += 1
    if doc.get("genres"):
        score += 1
    if doc.get("cast"):
        score += 1
    if doc.get("directors"):
        score += 1
    imdb = doc.get("imdb") or {}
    if isinstance(imdb, dict) and imdb.get("rating") is not None:
        score += 2
    return (score, doc["_id"])


def is_spam_or_junk_comment(raw_comment: Any, rating_raw: Any) -> bool:
    """Detect spam/junk comments while preserving valid rating-only reviews if rated 1..5."""
    if raw_comment is None:
        return True
    text = " ".join(str(raw_comment).split())
    lowered = text.lower()
    if lowered in _SPAM_EXACT_TOKENS:
        return True
    if text == "":
        return _parse_valid_int_rating(rating_raw) is None
    if not any(ch.isalnum() for ch in text):
        return True
    if _URL_RE.search(text) and len(_URL_RE.sub("", text).strip()) < 6:
        return True
    return False


def _parse_valid_int_rating(raw: Any) -> Optional[int]:
    if isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= 5:
        return raw
    return None


def normalize_review_rating(raw_rating: Any) -> tuple[Optional[int], bool]:
    """Return (normalized_rating, fixed_out_of_range_or_type)."""
    if raw_rating is None:
        return None, False
    if isinstance(raw_rating, bool):
        return None, True
    if isinstance(raw_rating, int):
        if 1 <= raw_rating <= 5:
            return raw_rating, False
        return max(1, min(5, raw_rating)), True
    if isinstance(raw_rating, float):
        if math.isnan(raw_rating) or math.isinf(raw_rating):
            return None, True
        clamped = max(1, min(5, int(round(raw_rating))))
        return clamped, True
    if isinstance(raw_rating, str):
        text = raw_rating.strip()
        if not text:
            return None, True
        match = _FLOAT_RE.search(text)
        if not match:
            return None, True
        clamped = max(1, min(5, int(round(float(match.group(0))))))
        return clamped, True
    return None, True


def _flush_audit_logs(db: Database, buffer: list[dict[str, Any]]) -> None:
    if not buffer:
        return
    audit_logs_collection(db).insert_many(buffer, ordered=False)
    buffer.clear()


def _append_audit_log(
    db: Database,
    buffer: list[dict[str, Any]],
    *,
    collection: str,
    document_id: str,
    action: str,
    field: str,
    before: Any,
    after: Any,
    reason: str,
    source: str = "clean-agent",
    model: Optional[str] = None,
) -> None:
    buffer.append(
        {
            "collection": collection,
            "document_id": document_id,
            "action": action,
            "field": field,
            "before": serialize_value(before),
            "after": serialize_value(after),
            "reason": reason,
            "source": source,
            "model": model,
            "timestamp": datetime.now(timezone.utc),
        }
    )
    if len(buffer) >= _AUDIT_BATCH_SIZE:
        _flush_audit_logs(db, buffer)


def _flush_bulk(collection: Any, ops: list[Any]) -> None:
    if not ops:
        return
    collection.bulk_write(ops, ordered=False)
    ops.clear()


def run_deterministic_cleaning(db: Database) -> dict[str, int]:
    """Execute deterministic normalization, deduplication, and purge on movies & reviews."""
    metrics = _empty_metrics()
    audit_buffer: list[dict[str, Any]] = []
    mov_col = movies_collection(db)
    rev_col = reviews_collection(db)

    # 1. Normalize movie fields
    movie_ops: list[UpdateOne] = []
    normalized_movies_meta: list[dict[str, Any]] = []

    for doc in mov_col.find({}):
        oid = doc["_id"]
        updates: dict[str, Any] = {}

        raw_title = doc.get("title")
        norm_title = _normalize_title(raw_title)
        if raw_title != norm_title and norm_title:
            updates["title"] = norm_title
            metrics["titles_trimmed"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="movies",
                document_id=str(oid),
                action="normalized",
                field="title",
                before=raw_title,
                after=norm_title,
                reason="Trimmed spurious whitespace from movie title",
            )

        raw_released = doc.get("released")
        norm_released = parse_released_date(raw_released)
        if isinstance(raw_released, str) or (
            raw_released is not None and not isinstance(raw_released, datetime)
        ):
            updates["released"] = norm_released

        raw_year = doc.get("year")
        norm_year = normalize_year(raw_year, norm_released)
        if isinstance(raw_year, bool) or raw_year != norm_year or (
            norm_year is not None and type(raw_year) is not int
        ):
            updates["year"] = norm_year
            metrics["years_normalized"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="movies",
                document_id=str(oid),
                action="normalized",
                field="year",
                before=raw_year,
                after=norm_year,
                reason="Normalized dirty year or rescued year from released date",
            )

        raw_runtime = doc.get("runtime")
        norm_runtime = normalize_runtime(raw_runtime)
        if isinstance(raw_runtime, bool) or raw_runtime != norm_runtime or (
            norm_runtime is not None and type(raw_runtime) is not int
        ):
            updates["runtime"] = norm_runtime
            metrics["runtimes_normalized"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="movies",
                document_id=str(oid),
                action="normalized",
                field="runtime",
                before=raw_runtime,
                after=norm_runtime,
                reason="Normalized runtime to positive integer minutes or null",
            )

        raw_genres = doc.get("genres")
        norm_genres = normalize_genres(raw_genres)
        if raw_genres != norm_genres:
            updates["genres"] = norm_genres
            metrics["genres_normalized"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="movies",
                document_id=str(oid),
                action="normalized",
                field="genres",
                before=raw_genres,
                after=norm_genres,
                reason="Normalized delimited or dirty genres into clean string array",
            )

        raw_imdb = doc.get("imdb")
        norm_imdb = normalize_imdb(raw_imdb)
        if _imdb_differs(raw_imdb, norm_imdb):
            updates["imdb"] = norm_imdb
            metrics["imdb_ratings_fixed"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="movies",
                document_id=str(oid),
                action="normalized",
                field="imdb",
                before=raw_imdb,
                after=norm_imdb,
                reason="Normalized IMDb rating/votes/id types and invalid values",
            )

        if updates:
            movie_ops.append(UpdateOne({"_id": oid}, {"$set": updates}))
            if len(movie_ops) >= _WRITE_BATCH_SIZE:
                _flush_bulk(mov_col, movie_ops)

        normalized_movies_meta.append(
            {
                "_id": oid,
                "title": norm_title or str(raw_title or ""),
                "year": norm_year,
                "imdb": norm_imdb,
                "plot": doc.get("plot"),
                "fullplot": doc.get("fullplot"),
                "poster": doc.get("poster"),
                "runtime": norm_runtime,
                "released": norm_released,
                "genres": norm_genres,
                "cast": doc.get("cast"),
                "directors": doc.get("directors"),
                "rated": doc.get("rated"),
            }
        )

    _flush_bulk(mov_col, movie_ops)

    # 2. Deduplicate redundant movies and remap review references first
    by_imdb: dict[int, list[dict[str, Any]]] = {}
    by_title_year: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for meta in normalized_movies_meta:
        imdb_id = (meta.get("imdb") or {}).get("id")
        if isinstance(imdb_id, int) and imdb_id > 0:
            by_imdb.setdefault(imdb_id, []).append(meta)
        title_key = (meta.get("title") or "").strip().lower()
        year_val = meta.get("year")
        if title_key and isinstance(year_val, int):
            by_title_year.setdefault((title_key, year_val), []).append(meta)

    dup_to_canonical: dict[ObjectId, ObjectId] = {}
    for groups in (by_imdb.values(), by_title_year.values()):
        for group in groups:
            if len(group) <= 1:
                continue
            active = [m for m in group if m["_id"] not in dup_to_canonical]
            if len(active) <= 1:
                continue
            canonical = max(
                active,
                key=lambda d: (_movie_richness_score(d)[0], -int(d["_id"].binary.hex(), 16)),
            )
            for item in active:
                if item["_id"] != canonical["_id"]:
                    dup_to_canonical[item["_id"]] = canonical["_id"]

    if dup_to_canonical:
        for dup_id, canon_id in dup_to_canonical.items():
            rev_col.update_many(
                {"movie_id": {"$in": [dup_id, str(dup_id)]}},
                {"$set": {"movie_id": canon_id}},
            )
        delete_ops = [DeleteOne({"_id": dup_id}) for dup_id in dup_to_canonical]
        for idx in range(0, len(delete_ops), _WRITE_BATCH_SIZE):
            mov_col.bulk_write(delete_ops[idx : idx + _WRITE_BATCH_SIZE], ordered=False)
        for dup_id, canon_id in dup_to_canonical.items():
            metrics["movies_deduplicated"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="movies",
                document_id=str(dup_id),
                action="deduplicated",
                field="_id",
                before=str(dup_id),
                after=str(canon_id),
                reason="Removed duplicate movie and remapped reviews to canonical movie",
            )

    valid_movie_ids: set[ObjectId] = {
        doc["_id"] for doc in mov_col.find({}, {"_id": 1})
    }

    # 3. Clean reviews (orphans, spam, ratings, dates) & track non-anonymous duplicates
    review_ops: list[Any] = []
    non_anon_votes: dict[tuple[ObjectId, str], list[tuple[datetime, ObjectId]]] = {}

    for rev in rev_col.find({}):
        oid = rev["_id"]
        raw_movie_id = rev.get("movie_id")
        movie_oid: Optional[ObjectId] = None
        movie_id_coerced = False
        if isinstance(raw_movie_id, ObjectId):
            movie_oid = raw_movie_id
        elif isinstance(raw_movie_id, str):
            try:
                movie_oid = ObjectId(raw_movie_id.strip())
                movie_id_coerced = True
            except (InvalidId, TypeError):
                movie_oid = None

        if movie_oid is None or movie_oid not in valid_movie_ids:
            review_ops.append(DeleteOne({"_id": oid}))
            metrics["orphan_reviews_deleted"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="reviews",
                document_id=str(oid),
                action="orphan_deleted",
                field="movie_id",
                before=raw_movie_id,
                after=None,
                reason="Deleted orphan review referencing non-existent or invalid movie_id",
            )
            if len(review_ops) >= _WRITE_BATCH_SIZE:
                _flush_bulk(rev_col, review_ops)
            continue

        raw_comment = rev.get("comment")
        raw_rating = rev.get("rating")
        if is_spam_or_junk_comment(raw_comment, raw_rating):
            review_ops.append(DeleteOne({"_id": oid}))
            metrics["spam_reviews_purged"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="reviews",
                document_id=str(oid),
                action="purged",
                field="comment",
                before=raw_comment,
                after=None,
                reason="Purged spam or junk review comment",
            )
            if len(review_ops) >= _WRITE_BATCH_SIZE:
                _flush_bulk(rev_col, review_ops)
            continue

        updates: dict[str, Any] = {}
        if movie_id_coerced:
            updates["movie_id"] = movie_oid

        clean_comment = " ".join(str(raw_comment or "").split())
        if raw_comment != clean_comment:
            updates["comment"] = clean_comment

        norm_rating, rating_fixed = normalize_review_rating(raw_rating)
        if rating_fixed:
            updates["rating"] = norm_rating
            metrics["out_of_range_ratings_fixed"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="reviews",
                document_id=str(oid),
                action="normalized",
                field="rating",
                before=raw_rating,
                after=norm_rating,
                reason="Normalized out-of-range or non-integer review rating",
            )

        raw_date = rev.get("date")
        norm_date = parse_released_date(raw_date)
        date_changed = False
        if norm_date is None:
            norm_date = datetime.now(timezone.utc)
            date_changed = True
        elif not isinstance(raw_date, datetime):
            date_changed = True

        if date_changed:
            updates["date"] = norm_date
            metrics["dates_normalized"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="reviews",
                document_id=str(oid),
                action="normalized",
                field="date",
                before=raw_date,
                after=norm_date,
                reason="Normalized review date to UTC ISODate",
            )

        if not isinstance(rev.get("rating_imputed_by_llm"), bool):
            updates["rating_imputed_by_llm"] = bool(rev.get("rating_imputed_by_llm", False))

        if updates:
            review_ops.append(UpdateOne({"_id": oid}, {"$set": updates}))
            if len(review_ops) >= _WRITE_BATCH_SIZE:
                _flush_bulk(rev_col, review_ops)

        user_id = str(rev.get("user_id") or "").strip()
        # Preserve usr_0000 (anonymous) as independent valid visitors!
        if user_id and user_id != "usr_0000":
            non_anon_votes.setdefault((movie_oid, user_id), []).append((norm_date, oid))

    _flush_bulk(rev_col, review_ops)

    # 4. Resolve duplicate votes (movie_id, user_id) excluding usr_0000
    dup_review_ops: list[DeleteOne] = []
    for (movie_oid, user_id), entries in non_anon_votes.items():
        if len(entries) <= 1:
            continue
        entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
        kept_oid = entries[0][1]
        for _, dup_oid in entries[1:]:
            dup_review_ops.append(DeleteOne({"_id": dup_oid}))
            metrics["duplicate_votes_resolved"] += 1
            _append_audit_log(
                db,
                audit_buffer,
                collection="reviews",
                document_id=str(dup_oid),
                action="deduplicated",
                field="movie_id,user_id",
                before=f"{movie_oid}:{user_id}",
                after=str(kept_oid),
                reason="Removed older duplicate vote for same user and movie",
            )
            if len(dup_review_ops) >= _WRITE_BATCH_SIZE:
                _flush_bulk(rev_col, dup_review_ops)

    _flush_bulk(rev_col, dup_review_ops)
    _flush_audit_logs(db, audit_buffer)
    return metrics


async def run_llm_imputation_via_mcp(
    db: Database,
    settings: Settings,
    *,
    mcp_client: Optional[MCPClient] = None,
    llm_client: Optional[LLMImputationClient] = None,
) -> int:
    """Use MCP tools + LLM to impute ratings for useful English reviews with rating=null."""
    llm = llm_client or LLMImputationClient(settings)
    rev_col = reviews_collection(db)
    imputed_total = 0
    processed_candidates = 0
    seen_ids: set[str] = set()
    skip = 0

    async def _run_with_client(client: MCPClient) -> int:
        nonlocal imputed_total, processed_candidates, skip
        semaphore = asyncio.Semaphore(settings.llm_concurrency)

        while True:
            if settings.llm_max_items > 0 and processed_candidates >= settings.llm_max_items:
                break

            batch_limit = settings.llm_batch_limit
            if settings.llm_max_items > 0:
                remaining = settings.llm_max_items - processed_candidates
                batch_limit = min(batch_limit, max(1, remaining))

            page = await client.get_reviews_for_rating_imputation(
                limit=batch_limit,
                min_comment_chars=10,
                english_only=True,
                skip=skip,
            )
            items = page.get("items") or []
            scanned = max(0, int(page.get("next_skip", skip)) - int(page.get("skip", skip)))
            if not items and not page.get("has_more"):
                break
            if scanned == 0 and not items:
                break

            candidates = []
            for item in items:
                review = item.get("review") or {}
                rid = review.get("_id")
                if not rid or rid in seen_ids:
                    continue
                seen_ids.add(rid)
                # Skip already-quarantined reviews so retries never loop
                try:
                    existing = rev_col.find_one(
                        {"_id": ObjectId(rid)},
                        {"rating_quarantined": 1},
                    )
                except InvalidId:
                    existing = None
                if existing and existing.get("rating_quarantined"):
                    continue
                candidates.append(item)

            async def _process_item(item: dict[str, Any]) -> bool:
                review = item["review"]
                movie = item.get("movie")
                rid = review["_id"]
                async with semaphore:
                    attempt = await llm.impute_rating(
                        movie=movie,
                        comment=review.get("comment") or "",
                    )
                if attempt.success and attempt.rating is not None and attempt.reason:
                    await client.update_review_rating(
                        review_id=rid,
                        rating=attempt.rating,
                        reason=attempt.reason,
                        model=settings.llm_model,
                        source="clean-agent",
                    )
                    return True

                # Quarantine on persistent LLM failure without blocking the batch
                err_reason = f"Quarantined after LLM failure: {attempt.error or 'invalid output'}"
                try:
                    rev_col.update_one(
                        {"_id": ObjectId(rid)},
                        {
                            "$set": {
                                "rating_quarantined": True,
                                "quarantine_reason": err_reason[:240],
                            }
                        },
                    )
                except InvalidId:
                    pass
                await client.record_audit_event(
                    collection="reviews",
                    document_id=rid,
                    action="normalized",
                    field="rating_quarantine",
                    before=None,
                    after=None,
                    reason=err_reason,
                    source="clean-agent",
                    model=settings.llm_model,
                    idempotency_key=f"quarantine:{rid}",
                )
                return False

            imputed_in_batch = 0
            if candidates:
                results = await asyncio.gather(
                    *(_process_item(item) for item in candidates)
                )
                imputed_in_batch = sum(1 for ok in results if ok)
                imputed_total += imputed_in_batch
                processed_candidates += len(candidates)

            skip += max(0, scanned - imputed_in_batch)
            if not page.get("has_more"):
                break
            if scanned == 0:
                break

        return imputed_total

    if mcp_client is not None:
        return await _run_with_client(mcp_client)

    last_exc: Optional[Exception] = None
    for attempt in range(1, 6):
        try:
            async with MCPClient(settings.mcp_server_url) as client:
                return await _run_with_client(client)
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "MCP connection/imputation attempt %d/5 failed (%s): %s",
                attempt,
                settings.mcp_server_url,
                exc,
            )
            if attempt < 5:
                await asyncio.sleep(2.0)

    raise RuntimeError(
        f"Failed to connect to MCP server at {settings.mcp_server_url}"
    ) from last_exc


async def run_cleaning_pipeline(
    db: Database,
    settings: Settings,
    runtime_state: CleaningRuntimeState,
    *,
    mcp_client: Optional[MCPClient] = None,
    llm_client: Optional[LLMImputationClient] = None,
) -> dict[str, Any]:
    """Run full cleaning pipeline once unless system_status.cleaned is already true."""
    status_col = system_status_collection(db)
    existing_status = status_col.find_one({"_id": "global"})
    if existing_status and existing_status.get("cleaned") is True:
        logger.info("Warm start detected (system_status.cleaned == true); skipping cleaning.")
        return {"skipped": True, "reason": "already_cleaned"}

    runtime_state.cleaning_in_progress = True
    runtime_state.last_error = None
    started_at = datetime.now(timezone.utc)

    try:
        ensure_indexes(db)
        status_col.update_one(
            {"_id": "global"},
            {
                "$set": {
                    "state": "CLEANING",
                    "cleaned": False,
                    "recommender_ready": False,
                    "updated_at": started_at,
                }
            },
            upsert=True,
        )
        audit_summary_collection(db).update_one(
            {"_id": "latest"},
            {
                "$set": {
                    "started_at": started_at,
                    "finished_at": None,
                    "metrics": _empty_metrics(),
                }
            },
            upsert=True,
        )

        det_metrics = await asyncio.to_thread(run_deterministic_cleaning, db)
        llm_imputed = await run_llm_imputation_via_mcp(
            db,
            settings,
            mcp_client=mcp_client,
            llm_client=llm_client,
        )
        det_metrics["ratings_imputed_by_llm"] = llm_imputed

        finished_at = datetime.now(timezone.utc)
        audit_summary_collection(db).update_one(
            {"_id": "latest"},
            {
                "$set": {
                    "started_at": started_at,
                    "finished_at": finished_at,
                    "metrics": det_metrics,
                }
            },
            upsert=True,
        )
        status_col.update_one(
            {"_id": "global"},
            {
                "$set": {
                    "state": "INDEXING",
                    "cleaned": True,
                    "recommender_ready": False,
                    "updated_at": finished_at,
                }
            },
            upsert=True,
        )
        try:
            await asyncio.to_thread(
                publish_data_cleaned,
                settings.rabbitmq_url,
                summary_metrics=det_metrics,
            )
        except Exception:
            status_col.update_one(
                {"_id": "global"},
                {
                    "$set": {
                        "state": "CLEANING",
                        "cleaned": False,
                        "recommender_ready": False,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
                upsert=True,
            )
            raise
        logger.info("Cleaning pipeline completed successfully: %s", det_metrics)
        return {"skipped": False, "metrics": det_metrics}
    except Exception as exc:
        runtime_state.last_error = f"{type(exc).__name__}: {exc}"
        logger.exception("Cleaning pipeline failed: %s", exc)
        raise
    finally:
        runtime_state.cleaning_in_progress = False
