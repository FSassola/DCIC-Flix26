from dataclasses import dataclass
import os

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

_VALID_LLM_PROVIDERS: tuple[str, ...] = ("gemini", "openai", "openai-compatible")


def _parse_int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.environ.get(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be >= {minimum}, got {value}")
    return value


def _parse_float_env(name: str, default: float, minimum: float = 0.1) -> float:
    raw = os.environ.get(name, str(default)).strip()
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a float, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be >= {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    mongo_db: str
    rabbitmq_url: str
    mcp_server_url: str
    llm_provider: str
    llm_api_key: str
    llm_model: str
    llm_base_url: str
    llm_timeout_seconds: float
    llm_max_retries: int
    llm_batch_limit: int
    llm_concurrency: int
    llm_max_items: int
    host: str
    port: int
    default_page_limit: int
    max_page_limit: int


def load_settings() -> Settings:
    mongo_uri = os.environ["MONGO_URI"].strip()
    mongo_db = os.environ["MONGO_DB"].strip()
    rabbitmq_url = os.environ["RABBITMQ_URL"].strip()
    mcp_server_url = os.environ["MCP_SERVER_URL"].strip()
    llm_provider = os.environ["LLM_PROVIDER"].strip().lower()
    llm_api_key = os.environ["LLM_API_KEY"].strip()
    llm_model = os.environ["LLM_MODEL"].strip()

    if not all(
        [
            mongo_uri,
            mongo_db,
            rabbitmq_url,
            mcp_server_url,
            llm_provider,
            llm_api_key,
            llm_model,
        ]
    ):
        raise ValueError("Required environment variables for clean-agent must be non-empty")

    if llm_provider not in _VALID_LLM_PROVIDERS:
        raise ValueError(
            f"LLM_PROVIDER must be one of {_VALID_LLM_PROVIDERS}, got {llm_provider!r}"
        )

    if llm_provider == "gemini":
        llm_base_url = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/")
    else:
        llm_base_url = os.environ["LLM_BASE_URL"].strip().rstrip("/")
        if not llm_base_url:
            raise ValueError(
                f"LLM_BASE_URL must be non-empty when LLM_PROVIDER={llm_provider!r}"
            )
    default_page_limit = _parse_int_env("AUDIT_DEFAULT_LIMIT", 20, minimum=1)
    max_page_limit = _parse_int_env("AUDIT_MAX_LIMIT", 100, minimum=1)
    if default_page_limit > max_page_limit:
        raise ValueError("AUDIT_DEFAULT_LIMIT cannot exceed AUDIT_MAX_LIMIT")

    return Settings(
        mongo_uri=mongo_uri,
        mongo_db=mongo_db,
        rabbitmq_url=rabbitmq_url,
        mcp_server_url=mcp_server_url,
        llm_provider=llm_provider,
        llm_api_key=llm_api_key,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
        llm_timeout_seconds=_parse_float_env("LLM_TIMEOUT_SECONDS", 20.0, minimum=1.0),
        llm_max_retries=_parse_int_env("LLM_MAX_RETRIES", 2, minimum=0),
        llm_batch_limit=_parse_int_env("LLM_BATCH_LIMIT", 20, minimum=1),
        llm_concurrency=_parse_int_env("LLM_CONCURRENCY", 4, minimum=1),
        llm_max_items=_parse_int_env("LLM_MAX_ITEMS", 0, minimum=0),
        host=os.environ.get("CLEAN_AGENT_HOST", "0.0.0.0").strip(),
        port=_parse_int_env("CLEAN_AGENT_PORT", 8004, minimum=1),
        default_page_limit=default_page_limit,
        max_page_limit=max_page_limit,
    )
