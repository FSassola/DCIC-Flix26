import os
from pathlib import Path
import sys
import types as py_types
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

# Stub optional runtime deps only when absent in the test environment.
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
    mcp_mod = py_types.ModuleType("mcp")
    mcp_client_mod = py_types.ModuleType("mcp.client")
    mcp_http_mod = py_types.ModuleType("mcp.client.streamable_http")
    mcp_mod.ClientSession = object
    mcp_http_mod.streamablehttp_client = lambda *args, **kwargs: None
    mcp_mod.client = mcp_client_mod
    mcp_client_mod.streamable_http = mcp_http_mod
    sys.modules["mcp"] = mcp_mod
    sys.modules["mcp.client"] = mcp_client_mod
    sys.modules["mcp.client.streamable_http"] = mcp_http_mod

from app.config import Settings, load_settings  # noqa: E402
from app.llm import (  # noqa: E402
    LLMTranslationError,
    TranslatedReviewItem,
    TranslationOutputSchema,
    build_translation_prompt,
)
from app.mcp_client import MCPClientError  # noqa: E402
from app.routes import router  # noqa: E402
from fastapi import FastAPI  # noqa: E402


def _make_settings() -> Settings:
    return Settings(
        mcp_server_url="http://localhost:8006/mcp",
        llm_provider="gemini",
        llm_api_key="test-key",
        llm_model="gemini-2.5-flash",
        llm_base_url="https://api.openai.com/v1",
        llm_timeout_seconds=10.0,
        llm_max_retries=1,
        host="0.0.0.0",
        port=8005,
    )


class FakeMCPClient:
    def __init__(self, bundle: dict, *, fail_on_get: Exception | None = None):
        self.bundle = bundle
        self.fail_on_get = fail_on_get
        self.get_calls: list[dict] = []
        self.save_calls: list[dict] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def get_movie_translation_bundle(
        self,
        *,
        movie_id: str,
        target_lang: str,
        review_limit: int = 20,
    ) -> dict:
        self.get_calls.append(
            {
                "movie_id": movie_id,
                "target_lang": target_lang,
                "review_limit": review_limit,
            }
        )
        if self.fail_on_get is not None:
            raise self.fail_on_get
        return self.bundle

    async def save_movie_translations(
        self,
        *,
        movie_id: str,
        target_lang: str,
        plot=None,
        fullplot=None,
        review_translations=None,
    ) -> dict:
        self.save_calls.append(
            {
                "movie_id": movie_id,
                "target_lang": target_lang,
                "plot": plot,
                "fullplot": fullplot,
                "review_translations": review_translations,
            }
        )
        return {
            "movie_id": movie_id,
            "lang": target_lang,
            "movie_updated": bool(plot or fullplot),
            "reviews_updated": len(review_translations or []),
        }


class FakeLLMClient:
    def __init__(
        self,
        response: TranslationOutputSchema | None = None,
        *,
        error: Exception | None = None,
    ):
        self.response = response or TranslationOutputSchema()
        self.error = error
        self.calls: list[dict] = []

    async def translate_missing(
        self,
        *,
        target_lang: str,
        movie_title: str,
        plot=None,
        fullplot=None,
        reviews=None,
    ) -> TranslationOutputSchema:
        self.calls.append(
            {
                "target_lang": target_lang,
                "movie_title": movie_title,
                "plot": plot,
                "fullplot": fullplot,
                "reviews": reviews,
            }
        )
        if self.error is not None:
            raise self.error
        return self.response


def _build_test_client(mcp_client: FakeMCPClient, llm_client: FakeLLMClient) -> TestClient:
    app = FastAPI()
    app.state.settings = _make_settings()
    app.state.mcp_client_factory = lambda _url: mcp_client
    app.state.llm_client = llm_client
    app.include_router(router)
    return TestClient(app)


class ConfigTests(unittest.TestCase):
    def test_load_settings_valid(self):
        env = {
            "MCP_SERVER_URL": "http://mcp:8006/mcp",
            "LLM_PROVIDER": "gemini",
            "LLM_API_KEY": "secret",
            "LLM_MODEL": "gemini-2.5-flash",
        }
        with patch.dict(os.environ, env, clear=True):
            cfg = load_settings()
        self.assertEqual(cfg.mcp_server_url, "http://mcp:8006/mcp")
        self.assertEqual(cfg.llm_provider, "gemini")
        self.assertEqual(cfg.port, 8005)
        self.assertEqual(cfg.host, "0.0.0.0")

    def test_load_settings_rejects_invalid_provider(self):
        env = {
            "MCP_SERVER_URL": "http://mcp:8006/mcp",
            "LLM_PROVIDER": "unknown-provider",
            "LLM_API_KEY": "secret",
            "LLM_MODEL": "model-x",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                load_settings()


class TranslateAgentRoutesTests(unittest.TestCase):
    MOVIE_ID = "507f1f77bcf86cd799439011"
    REV_1 = "507f1f77bcf86cd799439021"
    REV_2 = "507f1f77bcf86cd799439022"

    def test_health_endpoint(self):
        mcp = FakeMCPClient({"found": False})
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["service"], "translate-agent")
        self.assertEqual(data["llm_provider"], "gemini")

    def test_invalid_lang_rejected(self):
        mcp = FakeMCPClient({"found": False})
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "spanish", "review_limit": 20},
        )
        self.assertEqual(resp.status_code, 422)

    def test_invalid_movie_id_returns_400(self):
        mcp = FakeMCPClient({"found": False})
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.post(
            "/translate/movie/not-an-objectid",
            json={"target_lang": "es", "review_limit": 20},
        )
        self.assertEqual(resp.status_code, 400)

    def test_movie_not_found_returns_404(self):
        mcp = FakeMCPClient({"found": False, "movie": None, "reviews": []})
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "es", "review_limit": 10},
        )
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(len(llm.calls), 0)

    def test_full_cache_hit_skips_llm_and_save(self):
        bundle = {
            "found": True,
            "lang": "es",
            "movie": {
                "movie_id": self.MOVIE_ID,
                "title": "Inception",
                "original_plot": "A thief steals secrets.",
                "original_fullplot": "A skilled thief steals corporate secrets.",
                "translated_plot": "Un ladrón roba secretos.",
                "translated_fullplot": "Un hábil ladrón roba secretos corporativos.",
            },
            "reviews": [
                {
                    "review_id": self.REV_1,
                    "original_comment": "Amazing movie!",
                    "translated_comment": "¡Película increíble!",
                }
            ],
        }
        mcp = FakeMCPClient(bundle)
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "es", "review_limit": 20},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {
                "movie_id": self.MOVIE_ID,
                "lang": "es",
                "cached": True,
                "plot": "Un ladrón roba secretos.",
                "fullplot": "Un hábil ladrón roba secretos corporativos.",
                "reviews": [{"_id": self.REV_1, "comment": "¡Película increíble!"}],
            },
        )
        self.assertEqual(len(llm.calls), 0)
        self.assertEqual(len(mcp.save_calls), 0)

    def test_partial_cache_translates_only_missing_and_merges(self):
        bundle = {
            "found": True,
            "lang": "es",
            "movie": {
                "movie_id": self.MOVIE_ID,
                "title": "Inception",
                "original_plot": "A thief steals secrets.",
                "original_fullplot": "A skilled thief enters dreams.",
                "translated_plot": "Un ladrón roba secretos.",
                "translated_fullplot": None,
            },
            "reviews": [
                {
                    "review_id": self.REV_1,
                    "original_comment": "Great film!",
                    "translated_comment": "¡Gran película!",
                },
                {
                    "review_id": self.REV_2,
                    "original_comment": "Mind-bending ending.",
                    "translated_comment": None,
                },
            ],
        }
        llm_output = TranslationOutputSchema(
            plot=None,
            fullplot="Un hábil ladrón entra en los sueños.",
            reviews=[
                TranslatedReviewItem(
                    review_id=self.REV_2,
                    comment="Final alucinante.",
                )
            ],
        )
        mcp = FakeMCPClient(bundle)
        llm = FakeLLMClient(llm_output)
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "es", "review_limit": 20},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {
                "movie_id": self.MOVIE_ID,
                "lang": "es",
                "cached": False,
                "plot": "Un ladrón roba secretos.",
                "fullplot": "Un hábil ladrón entra en los sueños.",
                "reviews": [
                    {"_id": self.REV_1, "comment": "¡Gran película!"},
                    {"_id": self.REV_2, "comment": "Final alucinante."},
                ],
            },
        )
        # Single LLM call with only missing items
        self.assertEqual(len(llm.calls), 1)
        self.assertIsNone(llm.calls[0]["plot"])
        self.assertEqual(llm.calls[0]["fullplot"], "A skilled thief enters dreams.")
        self.assertEqual(
            llm.calls[0]["reviews"],
            [{"review_id": self.REV_2, "comment": "Mind-bending ending."}],
        )
        # Single save call with only newly translated items
        self.assertEqual(len(mcp.save_calls), 1)
        self.assertIsNone(mcp.save_calls[0]["plot"])
        self.assertEqual(
            mcp.save_calls[0]["fullplot"],
            "Un hábil ladrón entra en los sueños.",
        )
        self.assertEqual(
            mcp.save_calls[0]["review_translations"],
            [{"review_id": self.REV_2, "comment": "Final alucinante."}],
        )

    def test_empty_original_plots_return_null_without_llm(self):
        bundle = {
            "found": True,
            "lang": "pt-br",
            "movie": {
                "movie_id": self.MOVIE_ID,
                "title": "Silent Film",
                "original_plot": "",
                "original_fullplot": "",
                "translated_plot": None,
                "translated_fullplot": None,
            },
            "reviews": [],
        }
        mcp = FakeMCPClient(bundle)
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "pt-br", "review_limit": 5},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {
                "movie_id": self.MOVIE_ID,
                "lang": "pt-br",
                "cached": True,
                "plot": None,
                "fullplot": None,
                "reviews": [],
            },
        )
        self.assertEqual(len(llm.calls), 0)

    def test_llm_error_returns_502(self):
        bundle = {
            "found": True,
            "lang": "es",
            "movie": {
                "movie_id": self.MOVIE_ID,
                "title": "Matrix",
                "original_plot": "A hacker learns the truth.",
                "original_fullplot": "",
                "translated_plot": None,
                "translated_fullplot": None,
            },
            "reviews": [],
        }
        mcp = FakeMCPClient(bundle)
        llm = FakeLLMClient(error=LLMTranslationError("Upstream timeout"))
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "es", "review_limit": 20},
        )
        self.assertEqual(resp.status_code, 502)

    def test_mcp_error_returns_503(self):
        mcp = FakeMCPClient(
            {"found": False},
            fail_on_get=MCPClientError("MCP connection refused"),
        )
        llm = FakeLLMClient()
        client = _build_test_client(mcp, llm)

        resp = client.post(
            f"/translate/movie/{self.MOVIE_ID}",
            json={"target_lang": "es", "review_limit": 20},
        )
        self.assertEqual(resp.status_code, 503)

    def test_build_translation_prompt_includes_only_missing_fields(self):
        prompt = build_translation_prompt(
            target_lang="fr",
            movie_title="Matrix",
            plot="A hacker wakes up.",
            fullplot=None,
            reviews=[],
        )
        input_json = prompt.split("Input JSON:\n", 1)[1]
        self.assertIn("A hacker wakes up.", input_json)
        self.assertNotIn('"fullplot":', input_json)
        self.assertNotIn('"reviews":', input_json)


if __name__ == "__main__":
    unittest.main()
