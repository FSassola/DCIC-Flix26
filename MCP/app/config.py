from dataclasses import dataclass
import os
from typing import Literal

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

TransportType = Literal["stdio", "sse", "streamable-http"]

_VALID_TRANSPORTS: tuple[str, ...] = ("stdio", "sse", "streamable-http")


def _parse_int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be >= {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    mongo_db: str
    mcp_transport: TransportType
    mcp_host: str
    mcp_port: int
    mcp_default_limit: int
    mcp_max_limit: int
    mcp_max_text_chars: int


def load_settings() -> Settings:
    mongo_uri = os.environ["MONGO_URI"].strip()
    mongo_db = os.environ["MONGO_DB"].strip()
    if not mongo_uri or not mongo_db:
        raise ValueError("MONGO_URI and MONGO_DB must be non-empty")

    transport = os.environ.get("MCP_TRANSPORT", "streamable-http").strip().lower()
    if transport not in _VALID_TRANSPORTS:
        raise ValueError(
            f"MCP_TRANSPORT must be one of {_VALID_TRANSPORTS}, got {transport!r}"
        )

    mcp_host = os.environ.get("MCP_HOST", "0.0.0.0").strip()
    mcp_port = _parse_int_env("MCP_PORT", 8006, minimum=1)
    default_limit = _parse_int_env("MCP_DEFAULT_LIMIT", 20, minimum=1)
    max_limit = _parse_int_env("MCP_MAX_LIMIT", 50, minimum=1)
    max_text_chars = _parse_int_env("MCP_MAX_TEXT_CHARS", 600, minimum=50)

    if default_limit > max_limit:
        raise ValueError(
            f"MCP_DEFAULT_LIMIT ({default_limit}) cannot exceed MCP_MAX_LIMIT ({max_limit})"
        )

    return Settings(
        mongo_uri=mongo_uri,
        mongo_db=mongo_db,
        mcp_transport=transport,  # type: ignore[arg-type]
        mcp_host=mcp_host,
        mcp_port=mcp_port,
        mcp_default_limit=default_limit,
        mcp_max_limit=max_limit,
        mcp_max_text_chars=max_text_chars,
    )
