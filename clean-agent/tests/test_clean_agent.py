import asyncio
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import sys
import types as py_types
import unittest
from unittest.mock import patch

from bson import ObjectId
from pymongo import DeleteOne, UpdateOne

CLEAN_ROOT = Path(__file__).resolve().parents[1]
if str(CLEAN_ROOT) not in sys.path:
    sys.path.insert(0, str(CLEAN_ROOT))

from app.config import Settings, load_settings  # noqa: E402
from app.serializers import (  # noqa: E402
    AUDIT_METRIC_KEYS,
    serialize_audit_summary,
    serialize_system_status,
    serialize_value,
)

# Provide lightweight stub modules only when optional runtime deps (e.g. google.genai, mcp)
# are absent in the test runner environment, so cleaner logic can still be unit-tested.
if "google.genai" not in sys.modules:
    google_pkg = sys.modules.setdefault("google", py_types.ModuleType("google"))
    genai_mod = py_types.ModuleType("google.genai")
    genai_types_mod = py_types.ModuleType("google.genai.types")

    class _DummyClient:
        def __init__(self, *args, **kwargs):
            pass

    class _DummyConfig:
        def __init__(self, *args, **kwargs):
            pass

    genai_mod.Client = _DummyClient
    genai_types_mod.GenerateContentConfig = _DummyConfig
    genai_mod.types = genai_types_mod
    google_pkg.genai = genai_mod
    sys.modules["google.genai"] = genai_mod
    sys.modules["google.genai.types"] = genai_types_mod

if "mcp" not in sys.modules:
    mcp_pkg = py_types.ModuleType("mcp")
    mcp_client_pkg = py_types.ModuleType("mcp.client")
    mcp_stream_mod = py_types.ModuleType("mcp.client.streamable_http")
    mcp_pkg.ClientSession = object
    mcp_stream_mod.streamablehttp_client = lambda *a, **kw: None
    sys.modules["mcp"] = mcp_pkg
    sys.modules["mcp.client"] = mcp_client_pkg
    sys.modules["mcp.client.streamable_http"] = mcp_stream_mod

if "httpx" not in sys.modules:
    httpx_mod = py_types.ModuleType("httpx")
    httpx_mod.AsyncClient = object
    sys.modules["httpx"] = httpx_mod

if "pydantic" not in sys.modules:
    pyd_mod = py_types.ModuleType("pydantic")

    class _DummyBaseModel:
        pass

    pyd_mod.BaseModel = _DummyBaseModel
    pyd_mod.Field = lambda *a, **kw: None
    pyd_mod.field_validator = lambda *a, **kw: (lambda fn: fn)
    sys.modules["pydantic"] = pyd_mod

from app.cleaner import (  # noqa: E402
    CleaningRuntimeState,
    is_spam_or_junk_comment,
    normalize_genres,
    normalize_imdb,
    normalize_review_rating,
    normalize_runtime,
    normalize_year,
    parse_released_date,
    run_cleaning_pipeline,
    run_deterministic_cleaning,
)


def _match(doc: dict, filt: dict) -> bool:
    for key, expected in filt.items():
        val = doc.get(key)
        if isinstance(expected, dict):
            if "$in" in expected and val not in expected["$in"]:
                return False
        elif val != expected:
            return False
    return True


def _apply_proj(doc: dict, proj: dict | None) -> dict:
    if not proj:
        return dict(doc)
    out = {}
    if proj.get("_id", 1) and "_id" in doc:
        out["_id"] = doc["_id"]
    for k, inc in proj.items():
        if k != "_id" and inc and k in doc:
            out[k] = doc[k]
    return out


class FakeCollection:
    def __init__(self, docs: list[dict] | None = None):
        self.docs = list(docs or [])
        self.indexes = []

    def create_index(self, spec):
        self.indexes.append(spec)

    def find_one(self, filt: dict, projection: dict | None = None):
        for d in self.docs:
            if _match(d, filt):
                return _apply_proj(d, projection)
        return None

    def find(self, filt: dict | None = None, projection: dict | None = None):
        filt = filt or {}
        return [_apply_proj(d, projection) for d in self.docs if _match(d, filt)]

    def insert_many(self, docs: list[dict], ordered: bool = False):
        for d in docs:
            copy = dict(d)
            copy.setdefault("_id", ObjectId())
            self.docs.append(copy)

    def update_one(self, filt: dict, update: dict, upsert: bool = False):
        for d in self.docs:
            if _match(d, filt):
                d.update(update.get("$set", {}))
                return
        if upsert:
            new_doc = dict(filt)
            new_doc.update(update.get("$set", {}))
            new_doc.setdefault("_id", ObjectId())
            self.docs.append(new_doc)

    def update_many(self, filt: dict, update: dict):
        for d in self.docs:
            if _match(d, filt):
                d.update(update.get("$set", {}))

    def bulk_write(self, ops: list, ordered: bool = False):
        for op in ops:
            if isinstance(op, UpdateOne):
                self.update_one(op._filter, op._doc)
            elif isinstance(op, DeleteOne):
                self.docs = [d for d in self.docs if not _match(d, op._filter)]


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


def _sample_settings() -> Settings:
    return Settings(
        mongo_uri="mongodb://localhost:27017",
        mongo_db="dcic_flix",
        rabbitmq_url="amqp://guest:guest@localhost:5672/",
        mcp_server_url="http://localhost:8006/mcp",
        llm_provider="gemini",
        llm_api_key="test-key",
        llm_model="gemini-2.5-flash",
        llm_base_url="https://api.openai.com/v1",
        llm_timeout_seconds=10.0,
        llm_max_retries=1,
        llm_batch_limit=10,
        llm_concurrency=2,
        llm_max_items=0,
        host="0.0.0.0",
        port=8004,
        default_page_limit=20,
        max_page_limit=100,
    )


class TestConfigAndSerializers(unittest.TestCase):
    def test_load_settings_requires_env_vars(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(KeyError):
                load_settings()

    def test_load_settings_validates_provider(self):
        env = {
            "MONGO_URI": "mongodb://localhost:27017",
            "MONGO_DB": "dcic_flix",
            "RABBITMQ_URL": "amqp://guest:guest@localhost:5672/",
            "MCP_SERVER_URL": "http://localhost:8006/mcp",
            "LLM_PROVIDER": "unknown-llm",
            "LLM_API_KEY": "secret",
            "LLM_MODEL": "model-x",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                load_settings()

    def test_serializers_handle_objectid_datetime_nan(self):
        oid = ObjectId()
        dt = datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc)
        out = serialize_value({"_id": oid, "date": dt, "score": float("nan"), "inf": math.inf})
        self.assertEqual(out["_id"], str(oid))
        self.assertEqual(out["date"], "2026-02-01T12:00:00+00:00")
        self.assertIsNone(out["score"])
        self.assertIsNone(out["inf"])
        summary = serialize_audit_summary(None)
        self.assertEqual(set(summary["metrics"].keys()), set(AUDIT_METRIC_KEYS))
        status = serialize_system_status(None, cleaning_in_progress=True)
        self.assertEqual(status["state"], "CLEANING")
        self.assertTrue(status["cleaning_in_progress"])


class TestDeterministicCleaning(unittest.TestCase):
    def test_field_normalizers(self):
        dt = parse_released_date("2010-07-16")
        self.assertIsNotNone(dt)
        self.assertEqual(normalize_year("2010–", dt), 2010)
        self.assertEqual(normalize_year(None, dt), 2010)
        self.assertEqual(normalize_runtime("148 min"), 148)
        self.assertIsNone(normalize_runtime("-10"))
        self.assertIsNone(normalize_runtime(0))
        self.assertEqual(
            normalize_genres("Action, Sci-Fi | Action / Thriller"),
            ["Action", "Sci-Fi", "Thriller"],
        )
        imdb = normalize_imdb({"rating": "8.8", "votes": "1,500", "id": "1375666"})
        self.assertEqual(imdb, {"rating": 8.8, "votes": 1500, "id": 1375666})
        self.assertEqual(normalize_review_rating(10), (5, True))
        self.assertEqual(normalize_review_rating("4"), (4, True))
        self.assertEqual(normalize_review_rating(None), (None, False))
        self.assertTrue(is_spam_or_junk_comment("...", 5))
        self.assertTrue(is_spam_or_junk_comment("none", 4))
        self.assertTrue(is_spam_or_junk_comment("", None))
        self.assertFalse(is_spam_or_junk_comment("", 4))

    def test_deterministic_pipeline_preserves_usr_0000_and_cleans_anomalies(self):
        db = FakeDatabase()
        m1 = ObjectId()
        m2_dup = ObjectId()
        orphan_movie = ObjectId()

        db["movies"].docs.extend(
            [
                {
                    "_id": m1,
                    "title": "  The   Matrix ",
                    "year": "1999-",
                    "runtime": "136 min",
                    "genres": "Action, Sci-Fi",
                    "plot": "Neo discovers the truth.",
                    "imdb": {"rating": float("nan"), "votes": "100", "id": 133093},
                },
                {
                    "_id": m2_dup,
                    "title": "The Matrix",
                    "year": 1999,
                    "runtime": -5,
                    "genres": ["Action"],
                    "imdb": {"rating": 8.7, "votes": 100, "id": 133093},
                },
            ]
        )

        r_orphan = ObjectId()
        r_spam = ObjectId()
        r_dup_old = ObjectId()
        r_dup_new = ObjectId()
        r_anon_1 = ObjectId()
        r_anon_2 = ObjectId()

        db["reviews"].docs.extend(
            [
                {
                    "_id": r_orphan,
                    "movie_id": orphan_movie,
                    "user_id": "usr_0001",
                    "rating": 5,
                    "comment": "Good movie",
                    "date": "2025-01-01T00:00:00Z",
                },
                {
                    "_id": r_spam,
                    "movie_id": m1,
                    "user_id": "usr_0002",
                    "rating": None,
                    "comment": "test",
                    "date": "2025-01-01T00:00:00Z",
                },
                {
                    "_id": r_dup_old,
                    "movie_id": m2_dup,
                    "user_id": "usr_0003",
                    "rating": 9,
                    "comment": "Nice movie!",
                    "date": "2025-01-01T00:00:00Z",
                },
                {
                    "_id": r_dup_new,
                    "movie_id": m1,
                    "user_id": "usr_0003",
                    "rating": 5,
                    "comment": "Updated rating!",
                    "date": "2025-02-01T00:00:00Z",
                },
                {
                    "_id": r_anon_1,
                    "movie_id": m1,
                    "user_id": "usr_0000",
                    "user_name": "anonymous",
                    "rating": 5,
                    "comment": "Loved it!",
                    "date": "2025-01-05T00:00:00Z",
                },
                {
                    "_id": r_anon_2,
                    "movie_id": m1,
                    "user_id": "usr_0000",
                    "user_name": "anonymous",
                    "rating": 2,
                    "comment": "Not my taste.",
                    "date": "2025-01-06T00:00:00Z",
                },
            ]
        )

        metrics = run_deterministic_cleaning(db)
        self.assertEqual(metrics["movies_deduplicated"], 1)
        self.assertEqual(metrics["titles_trimmed"], 1)
        self.assertEqual(metrics["years_normalized"], 1)
        self.assertEqual(metrics["runtimes_normalized"], 2)
        self.assertEqual(metrics["genres_normalized"], 1)
        self.assertEqual(metrics["imdb_ratings_fixed"], 1)
        self.assertEqual(metrics["orphan_reviews_deleted"], 1)
        self.assertEqual(metrics["spam_reviews_purged"], 1)
        self.assertEqual(metrics["out_of_range_ratings_fixed"], 1)
        self.assertEqual(metrics["duplicate_votes_resolved"], 1)

        surviving_movies = db["movies"].docs
        self.assertEqual(len(surviving_movies), 1)
        self.assertEqual(surviving_movies[0]["_id"], m1)
        self.assertEqual(surviving_movies[0]["title"], "The Matrix")
        self.assertEqual(surviving_movies[0]["year"], 1999)

        surviving_review_ids = {d["_id"] for d in db["reviews"].docs}
        self.assertEqual(surviving_review_ids, {r_dup_new, r_anon_1, r_anon_2})
        self.assertGreater(len(db["audit_logs"].docs), 0)


class FakeMCPClient:
    def __init__(self, batches):
        self.batches = list(batches)
        self.updated = []
        self.recorded_events = []

    async def get_reviews_for_rating_imputation(self, **kwargs):
        if self.batches:
            return self.batches.pop(0)
        return {"items": [], "returned": 0, "skip": 0, "next_skip": 0, "has_more": False}

    async def update_review_rating(self, **kwargs):
        self.updated.append(kwargs)
        return {"status": "updated"}

    async def record_audit_event(self, **kwargs):
        self.recorded_events.append(kwargs)
        return {"_id": "log1", "created": True}


class FakeLLMClient:
    def __init__(self, responses: dict[str, tuple[bool, int | None, str | None, str | None]]):
        self.responses = responses

    async def impute_rating(self, *, movie, comment: str):
        from app.llm import ImputationAttemptResult

        ok, rating, reason, err = self.responses[comment]
        return ImputationAttemptResult(success=ok, rating=rating, reason=reason, error=err)


class TestLifecycleAndLLM(unittest.TestCase):
    def test_warm_start_skips_cleaning(self):
        db = FakeDatabase()
        db["system_status"].docs.append({"_id": "global", "state": "READY", "cleaned": True})
        state = CleaningRuntimeState()
        res = asyncio.run(run_cleaning_pipeline(db, _sample_settings(), state))
        self.assertTrue(res["skipped"])
        self.assertEqual(res["reason"], "already_cleaned")

    def test_cold_start_runs_mcp_llm_quarantine_and_publishes(self):
        db = FakeDatabase()
        m1 = ObjectId()
        r_ok = ObjectId()
        r_fail = ObjectId()
        db["movies"].docs.append(
            {"_id": m1, "title": "Inception", "year": 2010, "runtime": 148, "genres": ["Sci-Fi"]}
        )
        db["reviews"].docs.extend(
            [
                {
                    "_id": r_ok,
                    "movie_id": m1,
                    "user_id": "usr_0000",
                    "rating": None,
                    "comment": "Brilliant acting and unforgettable ending!",
                    "date": datetime(2025, 1, 1, tzinfo=timezone.utc),
                },
                {
                    "_id": r_fail,
                    "movie_id": m1,
                    "user_id": "usr_0005",
                    "rating": None,
                    "comment": "Ambiguous text that times out.",
                    "date": datetime(2025, 1, 2, tzinfo=timezone.utc),
                },
            ]
        )

        fake_mcp = FakeMCPClient(
            [
                {
                    "items": [
                        {
                            "review": {
                                "_id": str(r_ok),
                                "comment": "Brilliant acting and unforgettable ending!",
                            },
                            "movie": {"_id": str(m1), "title": "Inception", "genres": ["Sci-Fi"]},
                        },
                        {
                            "review": {
                                "_id": str(r_fail),
                                "comment": "Ambiguous text that times out.",
                            },
                            "movie": {"_id": str(m1), "title": "Inception", "genres": ["Sci-Fi"]},
                        },
                    ],
                    "returned": 2,
                    "skip": 0,
                    "next_skip": 2,
                    "has_more": False,
                }
            ]
        )
        fake_llm = FakeLLMClient(
            {
                "Brilliant acting and unforgettable ending!": (
                    True,
                    5,
                    "Strongly positive review.",
                    None,
                ),
                "Ambiguous text that times out.": (False, None, None, "TimeoutError"),
            }
        )

        published = []
        with patch("app.cleaner.publish_data_cleaned", side_effect=lambda *a, **kw: published.append(kw)):
            res = asyncio.run(
                run_cleaning_pipeline(
                    db,
                    _sample_settings(),
                    CleaningRuntimeState(),
                    mcp_client=fake_mcp,
                    llm_client=fake_llm,
                )
            )

        self.assertFalse(res["skipped"])
        self.assertEqual(res["metrics"]["ratings_imputed_by_llm"], 1)
        self.assertEqual(len(fake_mcp.updated), 1)
        self.assertEqual(fake_mcp.updated[0]["rating"], 5)
        self.assertEqual(len(fake_mcp.recorded_events), 1)
        self.assertEqual(fake_mcp.recorded_events[0]["field"], "rating_quarantine")
        quarantined_doc = db["reviews"].find_one({"_id": r_fail})
        self.assertTrue(quarantined_doc["rating_quarantined"])
        self.assertIsNone(quarantined_doc["rating"])

        status_doc = db["system_status"].find_one({"_id": "global"})
        self.assertEqual(status_doc["state"], "INDEXING")
        self.assertTrue(status_doc["cleaned"])
        self.assertEqual(len(published), 1)


if __name__ == "__main__":
    unittest.main()
