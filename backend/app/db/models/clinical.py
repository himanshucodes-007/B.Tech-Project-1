import uuid
from datetime import date, datetime
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base


class HealthParameter(Base):
    __tablename__ = "health_parameters"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    canonical_name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    loinc_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    aliases: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    plausible_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    plausible_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_trendable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ExtractedMedicalRecord(Base):
    __tablename__ = "extracted_medical_records"
    __table_args__ = (
        Index("ix_extracted_user_param_date", "user_id", "parameter_id", "report_date"),
        Index("ix_extracted_user_status", "user_id", "verification_status"),
        Index("ix_extracted_doc_page", "document_id", "page_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_documents.id", ondelete="CASCADE"), nullable=False
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    parameter_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("health_parameters.id", ondelete="SET NULL"), nullable=True
    )
    record_type: Mapped[str] = mapped_column(String(32), default="lab_result", nullable=False)
    parameter_name_raw: Mapped[str] = mapped_column(String(255), nullable=False)
    value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    comparator: Mapped[str | None] = mapped_column(String(8), nullable=True)
    unit_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    value_canonical: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_canonical: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ref_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    ref_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    ref_range_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    abnormal_flag: Mapped[str | None] = mapped_column(String(16), nullable=True)
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_quote: Mapped[str] = mapped_column(Text, nullable=False)
    quote_match_type: Mapped[str] = mapped_column(String(32), default="not_checked", nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="pending_review", nullable=False)
    corrected_from_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("extracted_medical_records.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    document = relationship("MedicalDocument", back_populates="extracted_records")
    parameter = relationship("HealthParameter")
    reviews = relationship("ExtractionReview", back_populates="record", cascade="all, delete-orphan")


class ExtractionReview(Base):
    __tablename__ = "extraction_reviews"
    __table_args__ = (
        Index("ix_extraction_reviews_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("extracted_medical_records.id", ondelete="CASCADE"), nullable=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_documents.id", ondelete="CASCADE"), nullable=False
    )
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    original_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    corrected_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    record = relationship("ExtractedMedicalRecord", back_populates="reviews")
