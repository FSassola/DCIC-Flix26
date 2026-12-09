import re
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.llm import LLMTranslationError
from app.mcp_client import MCPClientError

router = APIRouter()

_OBJECT_ID_RE = re.compile(r"^[0-9a-fA-F]{24}$")
_LANG_CODE_PATTERN = r"^[a-z]{2}(-[a-z]{2})?$"


class TranslateMovieRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_lang: str = Field(default="es", pattern=_LANG_CODE_PATTERN)
    review_limit: int = Field(default=20, ge=1, le=50)


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service": "translate-agent",
        "mcp_server_url": settings.mcp_server_url,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
    }


@router.post("/translate/movie/{movie_id}")
async def translate_movie(
    movie_id: str,
    body: TranslateMovieRequest,
    request: Request,
) -> dict[str, Any]:
    cleaned_movie_id = movie_id.strip()
    if not _OBJECT_ID_RE.match(cleaned_movie_id):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ObjectId for movie_id: {movie_id!r}",
        )

    settings = request.app.state.settings
    mcp_client_factory = request.app.state.mcp_client_factory
    llm_client = request.app.state.llm_client

    try:
        async with mcp_client_factory(settings.mcp_server_url) as mcp:
            bundle = await mcp.get_movie_translation_bundle(
                movie_id=cleaned_movie_id,
                target_lang=body.target_lang,
                review_limit=body.review_limit,
            )
            if not bundle.get("found"):
                raise HTTPException(
                    status_code=404,
                    detail=f"Movie not found: {cleaned_movie_id}",
                )

            movie = bundle.get("movie") or {}
            reviews = bundle.get("reviews") or []
            lang = str(bundle.get("lang") or body.target_lang)
            resolved_movie_id = str(movie.get("movie_id") or cleaned_movie_id)

            original_plot = (movie.get("original_plot") or "").strip()
            original_fullplot = (movie.get("original_fullplot") or "").strip()
            cached_plot: Optional[str] = movie.get("translated_plot")
            cached_fullplot: Optional[str] = movie.get("translated_fullplot")

            missing_plot = (
                original_plot if (original_plot and cached_plot is None) else None
            )
            missing_fullplot = (
                original_fullplot
                if (original_fullplot and cached_fullplot is None)
                else None
            )
            missing_reviews: list[dict[str, str]] = [
                {
                    "review_id": str(rev["review_id"]),
                    "comment": (rev.get("original_comment") or "").strip(),
                }
                for rev in reviews
                if rev.get("translated_comment") is None
                and (rev.get("original_comment") or "").strip()
            ]

            if (
                missing_plot is None
                and missing_fullplot is None
                and not missing_reviews
            ):
                return {
                    "movie_id": resolved_movie_id,
                    "lang": lang,
                    "cached": True,
                    "plot": cached_plot,
                    "fullplot": cached_fullplot,
                    "reviews": [
                        {
                            "_id": str(rev["review_id"]),
                            "comment": rev["translated_comment"],
                        }
                        for rev in reviews
                        if rev.get("translated_comment") is not None
                    ],
                }

            translated = await llm_client.translate_missing(
                target_lang=lang,
                movie_title=str(movie.get("title") or ""),
                plot=missing_plot,
                fullplot=missing_fullplot,
                reviews=missing_reviews,
            )

            new_plot = translated.plot if missing_plot is not None else None
            new_fullplot = translated.fullplot if missing_fullplot is not None else None
            new_reviews_by_id: dict[str, str] = {
                item.review_id: item.comment
                for item in translated.reviews
                if item.comment
            }
            review_translations_to_save = [
                {"review_id": rid, "comment": comment}
                for rid, comment in new_reviews_by_id.items()
            ]

            if (
                new_plot is not None
                or new_fullplot is not None
                or review_translations_to_save
            ):
                await mcp.save_movie_translations(
                    movie_id=resolved_movie_id,
                    target_lang=lang,
                    plot=new_plot,
                    fullplot=new_fullplot,
                    review_translations=review_translations_to_save or None,
                )

            final_plot = cached_plot if cached_plot is not None else new_plot
            final_fullplot = (
                cached_fullplot if cached_fullplot is not None else new_fullplot
            )
            final_reviews: list[dict[str, str]] = []
            for rev in reviews:
                rid = str(rev["review_id"])
                comment = rev.get("translated_comment")
                if comment is None:
                    comment = new_reviews_by_id.get(rid)
                if comment is not None:
                    final_reviews.append({"_id": rid, "comment": comment})

            return {
                "movie_id": resolved_movie_id,
                "lang": lang,
                "cached": False,
                "plot": final_plot,
                "fullplot": final_fullplot,
                "reviews": final_reviews,
            }
    except HTTPException:
        raise
    except LLMTranslationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except MCPClientError as exc:
        message = str(exc)
        status_code = 400 if "Invalid ObjectId" in message else 503
        raise HTTPException(status_code=status_code, detail=message) from exc
