import asyncio
from dataclasses import dataclass
import json
import logging
from typing import Any, Optional

from google import genai
from google.genai import types
import httpx
from pydantic import BaseModel, Field, field_validator

from app.config import Settings

logger = logging.getLogger(__name__)


class RatingImputationSchema(BaseModel):
    rating: int = Field(description="Integer sentiment rating strictly between 1 and 5.")
    reason: str = Field(
        description="Brief 1-sentence justification in English or Spanish for the rating."
    )

    @field_validator("rating")
    @classmethod
    def validate_rating(cls, value: int) -> int:
        if isinstance(value, bool) or not (1 <= value <= 5):
            raise ValueError(f"rating must be an integer between 1 and 5, got {value!r}")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = " ".join(str(value).split())
        if not cleaned:
            raise ValueError("reason must be non-empty")
        return cleaned[:240]


@dataclass(frozen=True)
class ImputationAttemptResult:
    success: bool
    rating: Optional[int] = None
    reason: Optional[str] = None
    error: Optional[str] = None


def build_imputation_prompt(
    *,
    movie: Optional[dict[str, Any]],
    comment: str,
) -> str:
    """Construct a minimal, token-bounded prompt for review rating inference."""
    movie_title = (movie or {}).get("title") or "Unknown"
    genres = ", ".join((movie or {}).get("genres") or []) or "Unknown"
    plot = ((movie or {}).get("plot") or "").strip()[:300] or "N/A"
    clean_comment = " ".join(comment.split())[:500]
    return (
        "Infer an integer movie review rating from 1 (very negative) to 5 (very positive) "
        "based on the user's review comment and minimal movie context.\n"
        "Return ONLY valid JSON with keys: {\"rating\": <int 1..5>, \"reason\": \"<brief justification>\"}.\n\n"
        f"Movie Title: {movie_title}\n"
        f"Genres: {genres}\n"
        f"Synopsis: {plot}\n"
        f"Review Comment: {clean_comment}\n"
    )


class LLMImputationClient:
    """LLM client supporting Google Gemini SDK and OpenAI-compatible HTTP endpoints."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._gemini_client = (
            genai.Client(api_key=settings.llm_api_key)
            if settings.llm_provider == "gemini"
            else None
        )

    async def _call_gemini(self, prompt: str) -> RatingImputationSchema:
        assert self._gemini_client is not None
        response = await asyncio.wait_for(
            self._gemini_client.aio.models.generate_content(
                model=self.settings.llm_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RatingImputationSchema,
                    temperature=0.0,
                ),
            ),
            timeout=self.settings.llm_timeout_seconds,
        )
        raw_text = (response.text or "").strip()
        if not raw_text:
            raise ValueError("Empty response from Gemini")
        return RatingImputationSchema.model_validate_json(raw_text)

    async def _call_openai_compatible(self, prompt: str) -> RatingImputationSchema:
        url = f"{self.settings.llm_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You infer integer movie ratings (1 to 5) from review text. "
                        "Respond strictly with JSON containing integer 'rating' (1..5) and string 'reason'."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        content = data["choices"][0]["message"]["content"]
        if isinstance(content, dict):
            return RatingImputationSchema.model_validate(content)
        parsed = json.loads(str(content).strip())
        return RatingImputationSchema.model_validate(parsed)

    async def _invoke_once(self, prompt: str) -> RatingImputationSchema:
        if self.settings.llm_provider == "gemini":
            return await self._call_gemini(prompt)
        return await self._call_openai_compatible(prompt)

    async def impute_rating(
        self,
        *,
        movie: Optional[dict[str, Any]],
        comment: str,
    ) -> ImputationAttemptResult:
        """Attempt rating inference with bounded retries and strict 1..5 validation."""
        prompt = build_imputation_prompt(movie=movie, comment=comment)
        max_attempts = 1 + self.settings.llm_max_retries
        last_error = "unknown error"

        for attempt in range(1, max_attempts + 1):
            try:
                parsed = await self._invoke_once(prompt)
                return ImputationAttemptResult(
                    success=True,
                    rating=parsed.rating,
                    reason=parsed.reason,
                )
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "LLM rating imputation attempt %d/%d failed: %s",
                    attempt,
                    max_attempts,
                    last_error,
                )
                if attempt < max_attempts:
                    await asyncio.sleep(min(1.5 * attempt, 3.0))

        return ImputationAttemptResult(success=False, error=last_error[:300])
