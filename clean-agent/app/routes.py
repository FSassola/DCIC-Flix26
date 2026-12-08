from typing import Any, Literal, Optional

from fastapi import APIRouter, Query, Request

from app.database import (
    audit_logs_collection,
    audit_summary_collection,
    system_status_collection,
)
from app.serializers import (
    serialize_audit_log,
    serialize_audit_summary,
    serialize_system_status,
)

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    runtime_state = request.app.state.runtime_state
    return {
        "status": "ok",
        "service": "clean-agent",
        "mcp_server_url": settings.mcp_server_url,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "cleaning_in_progress": runtime_state.cleaning_in_progress,
    }


@router.get("/status")
def get_status(request: Request) -> dict[str, Any]:
    db = request.app.state.db_provider()
    runtime_state = request.app.state.runtime_state
    doc = system_status_collection(db).find_one({"_id": "global"})
    return serialize_system_status(
        doc,
        cleaning_in_progress=runtime_state.cleaning_in_progress,
        last_error=runtime_state.last_error,
    )


@router.get("/audit/summary")
def get_audit_summary(request: Request) -> dict[str, Any]:
    db = request.app.state.db_provider()
    doc = audit_summary_collection(db).find_one({"_id": "latest"})
    return serialize_audit_summary(doc)


@router.get("/audit/logs")
def get_audit_logs(
    request: Request,
    collection: Optional[Literal["movies", "reviews"]] = Query(default=None),
    action: Optional[
        Literal["deduplicated", "normalized", "purged", "orphan_deleted", "llm_imputed"]
    ] = Query(default=None),
    field: Optional[str] = Query(default=None),
    document_id: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    model: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: Optional[int] = Query(default=None, ge=1),
) -> dict[str, Any]:
    settings = request.app.state.settings
    db = request.app.state.db_provider()

    effective_limit = min(
        limit if limit is not None else settings.default_page_limit,
        settings.max_page_limit,
    )

    filters: dict[str, Any] = {}
    if collection is not None:
        filters["collection"] = collection
    if action is not None:
        filters["action"] = action
    if field and field.strip():
        filters["field"] = field.strip()
    if document_id and document_id.strip():
        filters["document_id"] = document_id.strip()
    if source and source.strip():
        filters["source"] = source.strip()
    if model and model.strip():
        filters["model"] = model.strip()

    col = audit_logs_collection(db)
    total = col.count_documents(filters)
    cursor = (
        col.find(filters)
        .sort([("timestamp", -1), ("_id", -1)])
        .skip((page - 1) * effective_limit)
        .limit(effective_limit)
    )
    items = [serialize_audit_log(doc) for doc in cursor]
    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": effective_limit,
    }
