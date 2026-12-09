import math
from datetime import datetime
from typing import Any
from bson import ObjectId


def _serialize_value(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, dict):
        return {k: _serialize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    return value


def serialize_review(document: dict[str, Any]) -> dict[str, Any]:
    return _serialize_value(document)


def serialize_user(document: dict[str, Any]) -> dict[str, Any]:
    return _serialize_value(document)
