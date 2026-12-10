from datetime import date, datetime
import uuid
from pydantic import BaseModel, Field


class HealthParameterItem(BaseModel):
    id: str
    canonical_name: str
    loinc_code: str | None = None
    category: str
    canonical_unit: str | None = None
    aliases: list[str]
    is_trendable: bool

    model_config = {"from_attributes": True}


class ExtractedRecordItem(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str | None = None
    original_filename: str | None = None
    page_number: int
    parameter_id: str | None = None
    parameter_canonical_name: str | None = None
    record_type: str
    parameter_name_raw: str
    value_numeric: float | None = None
    value_text: str | None = None
    comparator: str | None = None
    unit_raw: str | None = None
    value_canonical: float | None = None
    unit_canonical: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    ref_range_raw: str | None = None
    abnormal_flag: str | None = None
    report_date: date | None = None
    source_quote: str
    quote_match_type: str
    confidence_score: float
    verification_status: str
    created_at: datetime
    updated_at: datetime


class ExtractionReviewItem(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    record_id: uuid.UUID | None = None
    document_id: uuid.UUID
    document_title: str | None = None
    reason_code: str
    severity: str
    details: str | None = None
    status: str
    original_payload: dict | None = None
    corrected_payload: dict | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class DocumentPageTextItem(BaseModel):
    page_number: int
    extraction_method: str
    ocr_confidence: float | None = None
    native_text: str | None = None
    ocr_text: str | None = None
    combined_text: str | None = None


class ExtractionRunResponse(BaseModel):
    document_id: uuid.UUID
    processing_status: str
    pages_processed: int
    extracted_count: int
    verified_count: int
    pending_review_count: int
    used_llm: bool
    warnings: list[str]
    patient_name_matched: bool | None = None


class RecordCorrectionRequest(BaseModel):
    parameter_id: str | None = None
    parameter_name_raw: str | None = Field(default=None, min_length=1, max_length=255)
    value_numeric: float | None = None
    value_text: str | None = Field(default=None, max_length=255)
    unit_raw: str | None = Field(default=None, max_length=64)
    ref_low: float | None = None
    ref_high: float | None = None
    abnormal_flag: str | None = Field(default=None, max_length=16)
    report_date: date | None = None
    verification_status: str = Field(default="verified", pattern="^(verified|rejected|pending_review)$")


class ReviewResolveRequest(BaseModel):
    action: str = Field(pattern="^(confirm|reject)$")
    notes: str | None = Field(default=None, max_length=500)
