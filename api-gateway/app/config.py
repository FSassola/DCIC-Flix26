import os
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


CATALOG_SERVICE_URL: str = _require_env("CATALOG_SERVICE_URL").rstrip("/")
REVIEWS_SERVICE_URL: str = _require_env("REVIEWS_SERVICE_URL").rstrip("/")
RECOMMENDATIONS_SERVICE_URL: str = _require_env("RECOMMENDATIONS_SERVICE_URL").rstrip("/")
CLEAN_AGENT_URL: str = _require_env("CLEAN_AGENT_URL").rstrip("/")
TRANSLATE_AGENT_URL: str = _require_env("TRANSLATE_AGENT_URL").rstrip("/")
RABBITMQ_URL: str = _require_env("RABBITMQ_URL")
