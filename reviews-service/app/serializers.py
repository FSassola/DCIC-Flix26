from datetime import datetime
from typing import Any

from bson import ObjectId


def _serialize_value(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def serialize_review(doc: dict[str, Any]) -> dict[str, Any]:
    serialized = {key: _serialize_value(value) for key, value in doc.items()}
    serialized.setdefault("rating_imputed_by_llm", False)
    return serialized

