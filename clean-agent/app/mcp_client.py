from contextlib import AsyncExitStack
import json
from typing import Any, Optional

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def _extract_tool_payload(result: Any) -> Any:
    """Extract structured JSON payload from an MCP CallToolResult."""
    text_parts: list[str] = []
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            text_parts.append(text)

    if getattr(result, "isError", False):
        detail = "\n".join(text_parts).strip() or "MCP tool returned an error"
        raise RuntimeError(detail)

    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        if isinstance(structured, dict) and "result" in structured and len(structured) == 1:
            return structured["result"]
        return structured

    joined = "\n".join(text_parts).strip()
    if not joined:
        return {}
    try:
        return json.loads(joined)
    except json.JSONDecodeError:
        return {"raw": joined}


class MCPClient:
    """Async Streamable HTTP client wrapper for the shared DCIC-Flix26 MCP server."""

    def __init__(self, server_url: str) -> None:
        self.server_url = server_url
        self._stack: Optional[AsyncExitStack] = None
        self._session: Optional[ClientSession] = None

    async def __aenter__(self) -> "MCPClient":
        self._stack = AsyncExitStack()
        read_stream, write_stream, _ = await self._stack.enter_async_context(
            streamablehttp_client(self.server_url)
        )
        self._session = await self._stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self._session.initialize()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self._session = None

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        if self._session is None:
            raise RuntimeError("MCPClient session is not active; use 'async with MCPClient(...)'")
        result = await self._session.call_tool(name, arguments or {})
        return _extract_tool_payload(result)

    async def get_reviews_for_rating_imputation(
        self,
        *,
        limit: int,
        min_comment_chars: int = 10,
        english_only: bool = True,
        skip: int = 0,
    ) -> dict[str, Any]:
        return await self.call_tool(
            "get_reviews_for_rating_imputation",
            {
                "limit": limit,
                "min_comment_chars": min_comment_chars,
                "english_only": english_only,
                "skip": skip,
            },
        )

    async def update_review_rating(
        self,
        *,
        review_id: str,
        rating: int,
        reason: str,
        model: str,
        source: str = "clean-agent",
    ) -> dict[str, Any]:
        return await self.call_tool(
            "update_review_curated_fields",
            {
                "review_id": review_id,
                "updates": {
                    "rating": rating,
                    "rating_imputed_by_llm": True,
                },
                "reason": reason,
                "source": source,
                "model": model,
                "write_audit_log": True,
            },
        )

    async def record_audit_event(
        self,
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
        idempotency_key: Optional[str] = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "collection": collection,
            "document_id": document_id,
            "action": action,
            "field": field,
            "before": before,
            "after": after,
            "reason": reason,
            "source": source,
        }
        if model is not None:
            args["model"] = model
        if idempotency_key is not None:
            args["idempotency_key"] = idempotency_key
        return await self.call_tool("record_audit_event", args)

    async def update_audit_summary(
        self,
        *,
        increments: Optional[dict[str, int]] = None,
        set_metrics: Optional[dict[str, int]] = None,
        started_at: Optional[str] = None,
        finished_at: Optional[str] = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if increments:
            args["increments"] = increments
        if set_metrics:
            args["set_metrics"] = set_metrics
        if started_at is not None:
            args["started_at"] = started_at
        if finished_at is not None:
            args["finished_at"] = finished_at
        return await self.call_tool("update_audit_summary", args)
