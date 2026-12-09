from contextlib import AsyncExitStack
import json
from typing import Any, Optional

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class MCPClientError(RuntimeError):
    """Raised when an MCP tool call or transport operation fails."""


def _extract_tool_payload(result: Any) -> Any:
    """Extract structured JSON payload from an MCP CallToolResult."""
    text_parts: list[str] = []
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            text_parts.append(text)

    if getattr(result, "isError", False):
        detail = "\n".join(text_parts).strip() or "MCP tool returned an error"
        raise MCPClientError(detail)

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
        try:
            read_stream, write_stream, _ = await self._stack.enter_async_context(
                streamablehttp_client(self.server_url)
            )
            self._session = await self._stack.enter_async_context(
                ClientSession(read_stream, write_stream)
            )
            await self._session.initialize()
        except Exception as exc:
            await self._stack.aclose()
            self._stack = None
            self._session = None
            raise MCPClientError(
                f"Failed to connect to MCP server at {self.server_url}: {exc}"
            ) from exc
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self._session = None

    async def call_tool(
        self,
        name: str,
        arguments: Optional[dict[str, Any]] = None,
    ) -> Any:
        if self._session is None:
            raise MCPClientError(
                "MCPClient session is not active; use 'async with MCPClient(...)'"
            )
        result = await self._session.call_tool(name, arguments or {})
        return _extract_tool_payload(result)

    async def get_movie_translation_bundle(
        self,
        *,
        movie_id: str,
        target_lang: str,
        review_limit: int = 20,
    ) -> dict[str, Any]:
        return await self.call_tool(
            "get_movie_translation_bundle",
            {
                "movie_id": movie_id,
                "target_lang": target_lang,
                "review_limit": review_limit,
            },
        )

    async def save_movie_translations(
        self,
        *,
        movie_id: str,
        target_lang: str,
        plot: Optional[str] = None,
        fullplot: Optional[str] = None,
        review_translations: Optional[list[dict[str, str]]] = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "movie_id": movie_id,
            "target_lang": target_lang,
        }
        if plot is not None and plot.strip():
            args["plot"] = plot.strip()
        if fullplot is not None and fullplot.strip():
            args["fullplot"] = fullplot.strip()
        if review_translations:
            args["review_translations"] = review_translations
        return await self.call_tool("save_movie_translations", args)
