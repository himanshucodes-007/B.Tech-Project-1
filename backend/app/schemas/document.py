from datetime import date, datetime
import uuid
from pydantic import BaseModel, EmailStr, Field


class DocumentPageInfo(BaseModel):
    id: uuid.UUID
    page_number: int
    extraction_method: str
    ocr_confidence: float | None = None
    has_preview: bool = False


class DocumentSummary(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    category: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    page_count: int
    document_date: date | None = None
    date_source: str | None = None
    processing_status: str
    uploaded_at: datetime
    is_shared_with_me: bool = False
    owner_email: str | None = None


class DocumentDetail(DocumentSummary):
    sha256: str
    pages: list[DocumentPageInfo]


class MultiUploadResponse(BaseModel):
    uploaded: list[DocumentSummary]
    skipped_duplicates: list[dict[str, str]]


class DocumentShareCreateRequest(BaseModel):
    target_email: EmailStr
    permission: str = Field(default="read", pattern="^(read)$")
    expires_at: datetime | None = None


class DocumentShareItem(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    shared_with_user_id: uuid.UUID
    shared_with_email: str
    permission: str
    expires_at: datetime | None = None
    created_at: datetime
