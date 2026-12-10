from datetime import datetime
import uuid
from pydantic import BaseModel, Field


class SourceCitationDTO(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    original_filename: str | None = None
    page_number: int
    chunk_id: uuid.UUID | None = None
    quote_excerpt: str
    relevance_score: float | None = None


class ChatMessageDTO(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    route_taken: str | None = None
    verification_status: str | None = None
    analytical_payload: dict | None = None
    created_at: datetime
    citations: list[SourceCitationDTO] = []


class ChatSessionDTO(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ChatSessionDetailDTO(ChatSessionDTO):
    messages: list[ChatMessageDTO]


class CreateSessionRequest(BaseModel):
    title: str = Field(default="New Medical Consultation", min_length=1, max_length=255)


class AskQuestionRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    document_id: uuid.UUID | None = None


class IndexDocumentResponse(BaseModel):
    document_id: uuid.UUID
    chunks_indexed: int
