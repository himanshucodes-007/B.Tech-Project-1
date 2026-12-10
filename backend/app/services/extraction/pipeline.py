from dataclasses import dataclass
from datetime import date
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models.clinical import ExtractedMedicalRecord, ExtractionReview, HealthParameter
from app.db.models.document import DocumentPage, MedicalDocument, MedicalReportMetadata
from app.db.models.user import User
from app.db.seed_parameters import seed_health_parameters
from app.services.extraction.extractor import extract_structured_from_pages
from app.services.ocr.pdf_extractor import extract_document_pages
from app.services.rag.indexer import index_document_chunks
from app.services.validation.dates import check_date_sanity, parse_date
from app.services.validation.validator import compare_patient_name, validate_extracted_item


@dataclass
class PipelineSummary:
    document_id: str
    processing_status: str
    pages_processed: int
    extracted_count: int
    verified_count: int
    pending_review_count: int
    used_llm: bool
    warnings: list[str]
    patient_name_matched: bool | None


async def run_document_extraction_pipeline(
    db: Session,
    *,
    document: MedicalDocument,
    owner: User,
    allow_llm: bool = True,
) -> PipelineSummary:
    """Run OCR/PDF text extraction, structured extraction, validation, and review queue storage."""
    seed_health_parameters(db)
    parameters = db.scalars(select(HealthParameter)).all()

    # 1. Extract text per page (PyMuPDF + OpenCV + Tesseract fallback)
    page_contents = extract_document_pages(document.storage_path, document.mime_type)
    warnings: list[str] = [p.warning for p in page_contents if p.warning]

    page_map: dict[int, DocumentPage] = {
        p.page_number: p
        for p in db.scalars(select(DocumentPage).where(DocumentPage.document_id == document.id)).all()
    }
    page_sources_by_no: dict[int, list[str | None]] = {}
    page_conf_by_no: dict[int, float | None] = {}

    for pc in page_contents:
        row = page_map.get(pc.page_number)
        if not row:
            row = DocumentPage(document_id=document.id, page_number=pc.page_number)
            db.add(row)
        row.native_text = pc.native_text
        row.ocr_text = pc.ocr_text
        row.combined_text = pc.combined_text
        row.extraction_method = pc.extraction_method
        row.ocr_confidence = pc.ocr_confidence
        page_sources_by_no[pc.page_number] = [pc.native_text, pc.ocr_text, pc.combined_text]
        page_conf_by_no[pc.page_number] = pc.ocr_confidence

    db.flush()

    if all(not pc.combined_text.strip() for pc in page_contents):
        status_val = (
            "ocr_unavailable"
            if any(pc.extraction_method == "ocr_unavailable" for pc in page_contents)
            else "no_text_extracted"
        )
        document.processing_status = status_val
        db.commit()
        return PipelineSummary(
            document_id=str(document.id),
            processing_status=status_val,
            pages_processed=len(page_contents),
            extracted_count=0,
            verified_count=0,
            pending_review_count=0,
            used_llm=False,
            warnings=warnings or ["No readable text could be extracted from this document."],
            patient_name_matched=None,
        )

    # 2. Structured extraction (deterministic + optional LLM)
    batch = await extract_structured_from_pages(
        [(pc.page_number, pc.combined_text) for pc in page_contents],
        allow_llm=allow_llm,
    )
    warnings.extend(batch.warnings)

    # 3. Document report metadata & patient identity check
    parsed_doc_date: date | None = document.document_date
    if batch.metadata.report_date_raw:
        pd = parse_date(batch.metadata.report_date_raw)
        if pd.iso_date:
            sane, _ = check_date_sanity(pd.iso_date, birth_date=owner.birth_date)
            if sane and parsed_doc_date is None:
                parsed_doc_date = pd.iso_date
                document.document_date = pd.iso_date
                document.date_source = "extracted_from_document"

    name_match = compare_patient_name(batch.metadata.patient_name, owner.full_name)
    meta_row = db.scalar(
        select(MedicalReportMetadata).where(MedicalReportMetadata.document_id == document.id)
    )
    if not meta_row:
        meta_row = MedicalReportMetadata(document_id=document.id)
        db.add(meta_row)
    meta_row.patient_name_on_doc = batch.metadata.patient_name
    meta_row.patient_name_matched = name_match
    meta_row.lab_or_facility_name = batch.metadata.lab_name
    meta_row.report_type = batch.metadata.report_type or document.category
    meta_row.report_date = parsed_doc_date

    # Clear prior auto-extracted unedited records & open reviews on re-run
    old_records = db.scalars(
        select(ExtractedMedicalRecord).where(
            and_(
                ExtractedMedicalRecord.document_id == document.id,
                ExtractedMedicalRecord.corrected_from_id.is_(None),
            )
        )
    ).all()
    for old_r in old_records:
        db.delete(old_r)
    old_reviews = db.scalars(
        select(ExtractionReview).where(
            and_(
                ExtractionReview.document_id == document.id,
                ExtractionReview.status == "open",
            )
        )
    ).all()
    for old_rev in old_reviews:
        db.delete(old_rev)
    db.flush()

    if name_match is False:
        db.add(
            ExtractionReview(
                user_id=document.user_id,
                record_id=None,
                document_id=document.id,
                reason_code="patient_name_mismatch",
                severity="high",
                details=(
                    f"Document patient name '{batch.metadata.patient_name}' does not match "
                    f"account holder '{owner.full_name}'."
                ),
                status="open",
                original_payload={"patient_name_on_doc": batch.metadata.patient_name},
            )
        )

    # 4. Validate every proposed item through Quote Gate + deterministic medical rules
    verified_count = 0
    pending_count = 0

    for raw_item in batch.items:
        sources = page_sources_by_no.get(raw_item.page_number, [])
        ocr_conf = page_conf_by_no.get(raw_item.page_number)
        validated = validate_extracted_item(
            raw_item,
            page_sources=sources,
            parameters=parameters,
            fallback_date=parsed_doc_date,
            birth_date=owner.birth_date,
            ocr_confidence=ocr_conf,
        )

        # If patient name explicitly mismatched, hold items in pending_review
        final_status = (
            "pending_review" if name_match is False else validated.verification_status
        )
        if final_status == "verified":
            verified_count += 1
        else:
            pending_count += 1

        rec = ExtractedMedicalRecord(
            user_id=document.user_id,
            document_id=document.id,
            page_number=validated.page_number,
            parameter_id=validated.parameter_id,
            record_type=validated.record_type,
            parameter_name_raw=validated.parameter_name_raw,
            value_numeric=validated.value_numeric,
            value_text=validated.value_text,
            comparator=validated.comparator,
            unit_raw=validated.unit_raw,
            value_canonical=validated.value_canonical,
            unit_canonical=validated.unit_canonical,
            ref_low=validated.ref_low,
            ref_high=validated.ref_high,
            ref_range_raw=validated.ref_range_raw,
            abnormal_flag=validated.abnormal_flag,
            report_date=validated.report_date,
            source_quote=validated.source_quote or raw_item.parameter_name_raw,
            quote_match_type=validated.quote_match_type,
            confidence_score=validated.confidence_score,
            verification_status=final_status,
        )
        db.add(rec)
        db.flush()

        for flag in validated.flags:
            db.add(
                ExtractionReview(
                    user_id=document.user_id,
                    record_id=rec.id,
                    document_id=document.id,
                    reason_code=flag.reason_code,
                    severity=flag.severity,
                    details=flag.details,
                    status="open",
                    original_payload={
                        "parameter_name_raw": validated.parameter_name_raw,
                        "value_numeric": validated.value_numeric,
                        "value_text": validated.value_text,
                        "unit_raw": validated.unit_raw,
                        "source_quote": validated.source_quote,
                    },
                )
            )

    doc_status = "needs_review" if (pending_count > 0 or name_match is False) else "extracted"
    document.processing_status = doc_status
    db.commit()

    # Automatically chunk & index into PostgreSQL FTS + Qdrant for RAG retrieval
    try:
        index_document_chunks(db, document=document)
    except Exception as exc:
        warnings.append(f"RAG indexing deferred: {exc}")

    return PipelineSummary(
        document_id=str(document.id),
        processing_status=doc_status,
        pages_processed=len(page_contents),
        extracted_count=verified_count + pending_count,
        verified_count=verified_count,
        pending_review_count=pending_count,
        used_llm=batch.used_llm,
        warnings=warnings,
        patient_name_matched=name_match,
    )
