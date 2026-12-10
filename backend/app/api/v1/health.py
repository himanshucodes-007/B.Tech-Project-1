import shutil
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from qdrant_client import QdrantClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.services.ocr.tesseract_ocr import resolve_tesseract_cmd

router = APIRouter(tags=["health"])


class ServiceStatus(BaseModel):
    status: str
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    timestamp: str
    services: dict[str, ServiceStatus]


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Reports real connectivity for PostgreSQL, Qdrant, and OCR/LLM configuration."""
    settings = get_settings()
    services: dict[str, ServiceStatus] = {}

    # 1. PostgreSQL check
    try:
        db.execute(text("SELECT 1"))
        services["postgresql"] = ServiceStatus(status="up")
    except Exception as exc:
        services["postgresql"] = ServiceStatus(status="down", detail=str(exc))

    # 2. Qdrant check
    try:
        client = QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key or None,
            timeout=2.0,
        )
        client.get_collections()
        services["qdrant"] = ServiceStatus(status="up")
    except Exception as exc:
        services["qdrant"] = ServiceStatus(status="down", detail=str(exc))

    # 3. Tesseract binary availability check
    tess_path = resolve_tesseract_cmd()
    if tess_path:
        services["tesseract_ocr"] = ServiceStatus(status="configured", detail=tess_path)
    else:
        services["tesseract_ocr"] = ServiceStatus(
            status="not_found",
            detail="Install Tesseract OCR or set TESSERACT_CMD in .env (needed in Phase 3).",
        )

    # 4. LLM config visibility (does not call external APIs on health check)
    provider = settings.llm_provider.lower().strip()
    if provider == "gemini" and not settings.effective_llm_api_key:
        services["llm_provider"] = ServiceStatus(
            status="not_configured",
            detail="Set LLM_API_KEY (or GEMINI_API_KEY) in .env for Gemini API.",
        )
    elif provider == "openai" and not settings.effective_llm_api_key:
        services["llm_provider"] = ServiceStatus(
            status="not_configured",
            detail="Set LLM_API_KEY in .env for OpenAI provider.",
        )
    else:
        services["llm_provider"] = ServiceStatus(
            status="configured",
            detail=f"{settings.llm_provider}:{settings.llm_model}",
        )

    overall = (
        "healthy"
        if services["postgresql"].status == "up" and services["qdrant"].status == "up"
        else "degraded"
    )

    return HealthResponse(
        status=overall,
        app_name=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc).isoformat(),
        services=services,
    )
