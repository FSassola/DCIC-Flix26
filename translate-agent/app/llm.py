import asyncio
import json
import logging
from typing import Any, Optional

from google import genai
from google.genai import types
import httpx
from pydantic import BaseModel, Field, field_validator

from app.config import Settings

logger = logging.getLogger(__name__)


class LLMTranslationError(RuntimeError):
    """Raised when the LLM translation call fails after configured retries."""


class TranslatedReviewItem(BaseModel):
    review_id: str = Field(description="Exact review_id of the translated review.")
    comment: str = Field(description="Translated review comment in the target language.")

    @field_validator("review_id")
    @classmethod
    def validate_review_id(cls, value: str) -> str:
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError("review_id must be non-empty")
        return cleaned

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, value: str) -> str:
        return str(value).strip()


class TranslationOutputSchema(BaseModel):
    plot: Optional[str] = Field(
        default=None,
        description="Translated short plot if provided in input, otherwise null.",
    )
    fullplot: Optional[str] = Field(
        default=None,
        description="Translated full plot if provided in input, otherwise null.",
    )
    reviews: list[TranslatedReviewItem] = Field(
        default_factory=list,
        description="Translated review comments matching the input review_ids.",
    )

    @field_validator("plot", "fullplot")
    @classmethod
    def normalize_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


def build_translation_prompt(
    *,
    target_lang: str,
    movie_title: str,
    plot: Optional[str],
    fullplot: Optional[str],
    reviews: list[dict[str, str]],
) -> str:
    """Build a single-shot prompt requesting structured JSON translation of missing texts only."""
    payload: dict[str, Any] = {
        "target_lang": target_lang,
        "movie_title_context": movie_title or "Unknown",
    }
    if plot is not None:
        payload["plot"] = plot
    if fullplot is not None:
        payload["fullplot"] = fullplot
    if reviews:
        payload["reviews"] = reviews

    serialized_input = json.dumps(payload, ensure_ascii=False)
    return (
        f"Translate ONLY the provided movie text fields into language '{target_lang}'.\n"
        "Rules:\n"
        "- Preserve meaning, tone, and proper nouns accurately.\n"
        "- Do NOT translate movie_title_context; it is only for context.\n"
        "- If 'plot' was not provided in input, return \"plot\": null.\n"
        "- If 'fullplot' was not provided in input, return \"fullplot\": null.\n"
        "- For each item in 'reviews', preserve the exact 'review_id' and return its translated 'comment'.\n"
        "- If 'reviews' was not provided in input, return \"reviews\": [].\n"
        "- Return ONLY valid JSON matching: "
        "{\"plot\": string|null, \"fullplot\": string|null, "
        "\"reviews\": [{\"review_id\": string, \"comment\": string}]}.\n\n"
        f"Input JSON:\n{serialized_input}\n"
    )


class LLMTranslationClient:
    """LLM client supporting Google Gemini SDK and OpenAI-compatible HTTP endpoints."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._gemini_client = (
            genai.Client(api_key=settings.llm_api_key)
            if settings.llm_provider == "gemini"
            else None
        )

    async def _call_gemini(self, prompt: str) -> TranslationOutputSchema:
        assert self._gemini_client is not None
        response = await asyncio.wait_for(
            self._gemini_client.aio.models.generate_content(
                model=self.settings.llm_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=TranslationOutputSchema,
                    temperature=0.1,
                ),
            ),
            timeout=self.settings.llm_timeout_seconds,
        )
        raw_text = (response.text or "").strip()
        if not raw_text:
            raise ValueError("Empty response from Gemini")
        return TranslationOutputSchema.model_validate_json(raw_text)

    async def _call_openai_compatible(self, prompt: str) -> TranslationOutputSchema:
        url = f"{self.settings.llm_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a professional movie content translator. "
                        "Respond strictly with valid JSON matching the requested schema."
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
            return TranslationOutputSchema.model_validate(content)
        parsed = json.loads(str(content).strip())
        return TranslationOutputSchema.model_validate(parsed)

    async def _invoke_once(self, prompt: str) -> TranslationOutputSchema:
        if self.settings.llm_provider == "gemini":
            return await self._call_gemini(prompt)
        return await self._call_openai_compatible(prompt)

    async def translate_missing(
        self,
        *,
        target_lang: str,
        movie_title: str,
        plot: Optional[str] = None,
        fullplot: Optional[str] = None,
        reviews: Optional[list[dict[str, str]]] = None,
    ) -> TranslationOutputSchema:
        """Translate all missing fields in a single LLM call with bounded retries."""
        review_items = reviews or []
        prompt = build_translation_prompt(
            target_lang=target_lang,
            movie_title=movie_title,
            plot=plot,
            fullplot=fullplot,
            reviews=review_items,
        )
        requested_review_ids = {item["review_id"] for item in review_items}
        max_attempts = 1 + self.settings.llm_max_retries
        last_error = "unknown error"

        for attempt in range(1, max_attempts + 1):
            try:
                parsed = await self._invoke_once(prompt)
                sanitized_reviews = [
                    item
                    for item in parsed.reviews
                    if item.review_id in requested_review_ids and item.comment
                ]
                return TranslationOutputSchema(
                    plot=parsed.plot if plot is not None else None,
                    fullplot=parsed.fullplot if fullplot is not None else None,
                    reviews=sanitized_reviews,
                )
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "LLM translation attempt %d/%d failed: %s",
                    attempt,
                    max_attempts,
                    last_error,
                )
                if attempt < max_attempts:
                    await asyncio.sleep(min(1.5 * attempt, 3.0))

        raise LLMTranslationError(f"LLM translation failed: {last_error[:300]}")
