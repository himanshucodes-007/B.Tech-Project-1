import uuid
from datetime import date, datetime
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base


class MedicalDocument(Base):
    __tablename__ = "medical_documents"
    __table_args__ = (
        Index("ix_medical_documents_user_uploaded", "user_id", "uploaded_at"),
        Index("ix_medical_documents_user_sha256", "user_id", "sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="other", nullable=False)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    document_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(32), default="uploaded", nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user = relationship("User", back_populates="documents")
    report_metadata = relationship(
        "MedicalReportMetadata", back_populates="document", uselist=False, cascade="all, delete-orphan"
    )
    pages = relationship("DocumentPage", back_populates="document", cascade="all, delete-orphan")
    extracted_records = relationship(
        "ExtractedMedicalRecord", back_populates="document", cascade="all, delete-orphan"
    )
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")


class MedicalReportMetadata(Base):
    __tablename__ = "medical_report_metadata"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_documents.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    patient_name_on_doc: Mapped[str | None] = mapped_column(String(255), nullable=True)
    patient_name_matched: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    lab_or_facility_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ordering_physician: Mapped[str | None] = mapped_column(String(255), nullable=True)
    report_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_convention: Mapped[str | None] = mapped_column(String(16), nullable=True)

    document = relationship("MedicalDocument", back_populates="report_metadata")


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint("document_id", "page_number", name="uq_document_pages_doc_page"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("medical_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    native_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    combined_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_preview_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    document = relationship("MedicalDocument", back_populates="pages")
