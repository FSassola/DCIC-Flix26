from datetime import datetime, timezone
import math
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from bson import ObjectId

MCP_ROOT = Path(__file__).resolve().parents[1]
if str(MCP_ROOT) not in sys.path:
    sys.path.insert(0, str(MCP_ROOT))

from app.config import load_settings  # noqa: E402
from app.serializers import (  # noqa: E402
    AUDIT_METRIC_KEYS,
    serialize_audit_summary,
    serialize_movie_compact,
    serialize_review_compact,
    serialize_value,
    truncate_text,
)

try:
    import pydantic  # noqa: F401
    HAS_PYDANTIC = True
except ImportError:
    HAS_PYDANTIC = False


class FakeCursor:
    def __init__(self, docs: list[dict]):
        self._docs = list(docs)

    def sort(self, key_or_list, direction=None):
        specs = key_or_list if isinstance(key_or_list, list) else [(key_or_list, direction or 1)]
        for field, order in reversed(specs):
            reverse = order < 0
            self._docs.sort(
                key=lambda d: (d.get(field) is None, str(d.get(field) or "")),
                reverse=reverse,
            )
        return self

    def skip(self, count: int):
        self._docs = self._docs[count:]
        return self

    def limit(self, count: int):
        self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(self._docs)


class FakeInsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class FakeUpdateResult:
    def __init__(self, upserted_id=None, modified_count=0):
        self.upserted_id = upserted_id
        self.modified_count = modified_count


def _match_filter(doc: dict, filt: dict) -> bool:
    for key, expected in filt.items():
        if key == "$or":
            if not any(_match_filter(doc, sub) for sub in expected):
                return False
            continue
        val = doc.get(key)
        if isinstance(expected, dict):
            if "$in" in expected and val not in expected["$in"]:
                return False
            if "$ne" in expected and val == expected["$ne"]:
                return False
            if "$type" in expected and expected["$type"] == "string" and not isinstance(val, str):
                return False
            if "$regex" in expected:
                import re

                flags = re.IGNORECASE if expected.get("$options") == "i" else 0
                if not isinstance(val, str) or not re.search(expected["$regex"], val, flags):
                    return False
        else:
            if val != expected:
                return False
    return True


def _apply_projection(doc: dict, projection: dict | None) -> dict:
    if not projection:
        return dict(doc)
    out = {}
    if projection.get("_id", 1):
        if "_id" in doc:
            out["_id"] = doc["_id"]
    for key, include in projection.items():
        if key != "_id" and include and key in doc:
            out[key] = doc[key]
    return out


class FakeCollection:
    def __init__(self, docs: list[dict] | None = None):
        self.docs: list[dict] = list(docs or [])
        self.last_pipeline = None

    def find_one(self, filt: dict, projection: dict | None = None):
        for doc in self.docs:
            if _match_filter(doc, filt):
                return _apply_projection(doc, projection)
        return None

    def find(self, filt: dict | None = None, projection: dict | None = None):
        filt = filt or {}
        matched = [_apply_projection(d, projection) for d in self.docs if _match_filter(d, filt)]
        return FakeCursor(matched)

    def count_documents(self, filt: dict) -> int:
        return sum(1 for d in self.docs if _match_filter(d, filt))

    def insert_one(self, doc: dict) -> FakeInsertResult:
        copy = dict(doc)
        copy.setdefault("_id", ObjectId())
        self.docs.append(copy)
        return FakeInsertResult(copy["_id"])

    def update_one(self, filt: dict, update: dict, upsert: bool = False) -> FakeUpdateResult:
        for doc in self.docs:
            if _match_filter(doc, filt):
                if "$set" in update:
                    doc.update(update["$set"])
                return FakeUpdateResult(modified_count=1)
        if upsert:
            new_doc = dict(filt)
            new_doc.update(update.get("$setOnInsert", {}))
            new_doc.update(update.get("$set", {}))
            new_doc.setdefault("_id", ObjectId())
            self.docs.append(new_doc)
            return FakeUpdateResult(upserted_id=new_doc["_id"])
        return FakeUpdateResult()

    def find_one_and_update(self, filt: dict, update: dict, upsert: bool = False, return_document=None):
        target = None
        for doc in self.docs:
            if _match_filter(doc, filt):
                target = doc
                break
        if target is None and upsert:
            target = dict(filt)
            self.docs.append(target)
        if target is None:
            return None
        for key, val in update.get("$set", {}).items():
            if key.startswith("metrics."):
                metric_name = key.split(".", 1)[1]
                target.setdefault("metrics", {})[metric_name] = val
            else:
                target[key] = val
        for key, delta in update.get("$inc", {}).items():
            if key.startswith("metrics."):
                metric_name = key.split(".", 1)[1]
                metrics = target.setdefault("metrics", {})
                metrics[metric_name] = int(metrics.get(metric_name, 0)) + delta
        return dict(target)

    def aggregate(self, pipeline: list[dict]):
        self.last_pipeline = pipeline
        return []


class FakeDatabase(dict):
    def __init__(self):
        super().__init__(
            {
                "movies": FakeCollection(),
                "reviews": FakeCollection(),
                "audit_summary": FakeCollection(),
                "audit_logs": FakeCollection(),
                "system_status": FakeCollection(),
            }
        )


class FakeFastMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn

        return decorator


class TestConfigAndSerializers(unittest.TestCase):
    def test_load_settings_requires_mongo_env(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(KeyError):
                load_settings()

    def test_load_settings_validates_limits_and_transport(self):
        env = {
            "MONGO_URI": "mongodb://localhost:27017",
            "MONGO_DB": "dcic_flix",
            "MCP_TRANSPORT": "streamable-http",
            "MCP_PORT": "8006",
            "MCP_DEFAULT_LIMIT": "10",
            "MCP_MAX_LIMIT": "25",
            "MCP_MAX_TEXT_CHARS": "300",
        }
        with patch.dict(os.environ, env, clear=True):
            cfg = load_settings()
        self.assertEqual(cfg.mcp_port, 8006)
        self.assertEqual(cfg.mcp_default_limit, 10)
        self.assertEqual(cfg.mcp_max_limit, 25)

    def test_serialize_value_handles_objectid_datetime_nan_inf(self):
        oid = ObjectId()
        dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        out = serialize_value(
            {
                "_id": oid,
                "date": dt,
                "nan": float("nan"),
                "inf": math.inf,
            }
        )
        self.assertEqual(out["_id"], str(oid))
        self.assertEqual(out["date"], "2026-01-02T03:04:05+00:00")
        self.assertIsNone(out["nan"])
        self.assertIsNone(out["inf"])

    def test_truncate_and_compact_serializers(self):
        movie_id = ObjectId()
        review_id = ObjectId()
        movie = serialize_movie_compact(
            {
                "_id": movie_id,
                "title": "The Matrix",
                "year": 1999,
                "runtime": 136,
                "genres": ["Action", "Sci-Fi"],
                "languages": ["English"],
                "plot": "A" * 120,
                "fullplot": "Very long plot",
                "cast": ["Keanu Reeves"],
                "poster": "https://example.com/p.jpg",
            },
            max_text_chars=50,
            include_fullplot=False,
        )
        self.assertEqual(movie["_id"], str(movie_id))
        self.assertLessEqual(len(movie["plot"]), 50)
        self.assertNotIn("fullplot", movie)
        self.assertNotIn("cast", movie)
        self.assertNotIn("poster", movie)

        review = serialize_review_compact(
            {
                "_id": review_id,
                "movie_id": movie_id,
                "user_id": "usr_0000",
                "user_name": "anonymous",
                "user_email": "anon@example.com",
                "rating": None,
                "comment": "Great movie with unforgettable action scenes.",
                "date": datetime(2025, 5, 1, tzinfo=timezone.utc),
            },
            max_text_chars=100,
        )
        self.assertNotIn("user_email", review)
        self.assertEqual(review["user_id"], "usr_0000")
        self.assertIsNone(review["rating"])

    def test_audit_summary_defaults(self):
        summary = serialize_audit_summary(None)
        self.assertEqual(summary["_id"], "latest")
        self.assertEqual(set(summary["metrics"].keys()), set(AUDIT_METRIC_KEYS))
        self.assertTrue(all(v == 0 for v in summary["metrics"].values()))

    def test_truncate_text_preserves_short(self):
        self.assertEqual(truncate_text("  hello world  ", 50), "hello world")


@unittest.skipUnless(HAS_PYDANTIC, "pydantic not installed in current Python environment")
class TestMcpTools(unittest.TestCase):
    def setUp(self):
        from app.config import Settings
        from app.tools import register_tools

        self.db = FakeDatabase()
        self.settings = Settings(
            mongo_uri="mongodb://localhost:27017",
            mongo_db="dcic_flix",
            mcp_transport="streamable-http",
            mcp_host="0.0.0.0",
            mcp_port=8006,
            mcp_default_limit=5,
            mcp_max_limit=10,
            mcp_max_text_chars=200,
        )
        self.mcp = FakeFastMCP()
        register_tools(self.mcp, lambda: self.db, self.settings)
        self.tools = self.mcp.tools

        self.movie_oid = ObjectId()
        self.db["movies"].docs.append(
            {
                "_id": self.movie_oid,
                "title": "Inception",
                "year": 2010,
                "runtime": 148,
                "genres": ["Action", "Sci-Fi"],
                "languages": ["English"],
                "plot": "A thief steals secrets through dream-sharing technology.",
                "fullplot": "Extended plot text.",
                "imdb": {"rating": 8.8, "votes": 2000000, "id": 1375666},
            }
        )

    def test_get_reviews_for_rating_imputation_filters_english_and_adds_movie_context(self):
        rev_en = ObjectId()
        rev_es = ObjectId()
        rev_rated = ObjectId()
        self.db["reviews"].docs.extend(
            [
                {
                    "_id": rev_en,
                    "movie_id": self.movie_oid,
                    "user_id": "usr_0000",
                    "user_name": "anonymous",
                    "rating": None,
                    "comment": "Amazing film with brilliant acting and plot twists.",
                    "date": datetime(2025, 1, 1, tzinfo=timezone.utc),
                },
                {
                    "_id": rev_es,
                    "movie_id": self.movie_oid,
                    "user_id": "usr_0010",
                    "user_name": "Ana",
                    "rating": None,
                    "comment": "Muy buena película pero el final es lento.",
                    "date": datetime(2025, 1, 2, tzinfo=timezone.utc),
                },
                {
                    "_id": rev_rated,
                    "movie_id": self.movie_oid,
                    "user_id": "usr_0011",
                    "user_name": "Bob",
                    "rating": 5,
                    "comment": "Loved this movie so much!",
                    "date": datetime(2025, 1, 3, tzinfo=timezone.utc),
                },
            ]
        )

        res = self.tools["get_reviews_for_rating_imputation"](english_only=True)
        self.assertEqual(res["returned"], 1)
        self.assertEqual(res["items"][0]["review"]["_id"], str(rev_en))
        self.assertEqual(res["items"][0]["review"]["user_id"], "usr_0000")
        self.assertEqual(res["items"][0]["movie"]["title"], "Inception")

    def test_duplicate_vote_candidates_excludes_usr_0000(self):
        self.tools["get_duplicate_vote_candidates"](limit=50)
        pipeline = self.db["reviews"].last_pipeline
        self.assertEqual(pipeline[0], {"$match": {"user_id": {"$ne": "usr_0000"}}})
        self.assertEqual(pipeline[-1], {"$limit": 10})

    def test_update_movie_curated_fields_is_idempotent_and_merges_imdb(self):
        from app.tools import ImdbUpdate, MovieCuratedUpdate

        first = self.tools["update_movie_curated_fields"](
            movie_id=str(self.movie_oid),
            updates=MovieCuratedUpdate(imdb=ImdbUpdate(rating=8.9)),
            reason="Fix imdb rating precision",
            source="clean-agent",
        )
        self.assertEqual(first["status"], "updated")
        self.assertEqual(first["updated_fields"], ["imdb"])
        self.assertEqual(self.db["movies"].docs[0]["imdb"]["votes"], 2000000)

        second = self.tools["update_movie_curated_fields"](
            movie_id=str(self.movie_oid),
            updates=MovieCuratedUpdate(imdb=ImdbUpdate(rating=8.9)),
            reason="Fix imdb rating precision",
            source="clean-agent",
        )
        self.assertEqual(second["status"], "unchanged")
        self.assertEqual(len(self.db["audit_logs"].docs), 1)

    def test_update_review_curated_fields_protects_anonymous_and_imputes_idempotently(self):
        from app.tools import ReviewCuratedUpdate

        rev_id = ObjectId()
        self.db["reviews"].docs.append(
            {
                "_id": rev_id,
                "movie_id": self.movie_oid,
                "user_id": "usr_0000",
                "user_name": "anonymous",
                "rating": None,
                "comment": "Really enjoyed the soundtrack and story.",
                "date": datetime(2025, 2, 1, tzinfo=timezone.utc),
                "rating_imputed_by_llm": False,
            }
        )

        res = self.tools["update_review_curated_fields"](
            review_id=str(rev_id),
            updates=ReviewCuratedUpdate(rating=5, rating_imputed_by_llm=True),
            reason="Strongly positive English review comment",
            source="clean-agent",
            model="gemini-2.5-flash",
        )
        self.assertEqual(res["status"], "updated")
        self.assertTrue(res["is_anonymous_visitor"])
        self.assertEqual(len(res["audit_log_ids"]), 1)
        log = self.db["audit_logs"].docs[0]
        self.assertEqual(log["action"], "llm_imputed")
        self.assertEqual(log["model"], "gemini-2.5-flash")
        self.assertEqual(self.db["reviews"].docs[0]["user_id"], "usr_0000")

        res_repeat = self.tools["update_review_curated_fields"](
            review_id=str(rev_id),
            updates=ReviewCuratedUpdate(rating=5, rating_imputed_by_llm=True),
            reason="Strongly positive English review comment",
            source="clean-agent",
            model="gemini-2.5-flash",
        )
        self.assertEqual(res_repeat["status"], "unchanged")
        self.assertEqual(len(self.db["audit_logs"].docs), 1)

    def test_audit_summary_and_idempotent_audit_event(self):
        first = self.tools["record_audit_event"](
            collection="reviews",
            document_id=str(ObjectId()),
            action="purged",
            field="comment",
            before="http://spam.example",
            after=None,
            reason="Spam URL comment",
            source="clean-agent",
            idempotency_key="purge-1",
        )
        second = self.tools["record_audit_event"](
            collection="reviews",
            document_id=str(ObjectId()),
            action="purged",
            field="comment",
            before="http://spam.example",
            after=None,
            reason="Spam URL comment",
            source="clean-agent",
            idempotency_key="purge-1",
        )
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["_id"], second["_id"])

        summary = self.tools["update_audit_summary"](
            increments={"spam_reviews_purged": 1, "ratings_imputed_by_llm": 2},
            started_at="2026-12-08T00:00:00Z",
        )
        self.assertEqual(summary["metrics"]["spam_reviews_purged"], 1)
        self.assertEqual(summary["metrics"]["ratings_imputed_by_llm"], 2)


if __name__ == "__main__":
    unittest.main()
