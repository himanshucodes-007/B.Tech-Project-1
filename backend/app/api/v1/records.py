from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.documents import _get_accessible_document
from app.core.dependencies import get_current_user
from app.db.models.clinical import ExtractedMedicalRecord, ExtractionReview, HealthParameter
from app.db.models.document import DocumentPage, MedicalDocument
from app.db.models.user import User
from app.db.seed_parameters import seed_health_parameters
from app.db.session import get_db
from app.schemas.record import (
    DocumentPageTextItem,
    ExtractedRecordItem,
    ExtractionReviewItem,
    ExtractionRunResponse,
    HealthParameterItem,
    RecordCorrectionRequest,
    ReviewResolveRequest,
)
from app.services.audit import log_audit
from app.services.extraction.pipeline import run_document_extraction_pipeline
from app.services.validation.units import convert_to_canonical

router = APIRouter(prefix="/records", tags=["extracted_records"])


def _to_record_dto(rec: ExtractedMedicalRecord) -> ExtractedRecordItem:
    return ExtractedRecordItem(
        id=rec.id,
        user_id=rec.user_id,
        document_id=rec.document_id,
        document_title=rec.document.title if rec.document else None,
        original_filename=rec.document.original_filename if rec.document else None,
        page_number=rec.page_number,
        parameter_id=rec.parameter_id,
        parameter_canonical_name=rec.parameter.canonical_name if rec.parameter else None,
        record_type=rec.record_type,
        parameter_name_raw=rec.parameter_name_raw,
        value_numeric=rec.value_numeric,
        value_text=rec.value_text,
        comparator=rec.comparator,
        unit_raw=rec.unit_raw,
        value_canonical=rec.value_canonical,
        unit_canonical=rec.unit_canonical,
        ref_low=rec.ref_low,
        ref_high=rec.ref_high,
        ref_range_raw=rec.ref_range_raw,
        abnormal_flag=rec.abnormal_flag,
        report_date=rec.report_date,
        source_quote=rec.source_quote,
        quote_match_type=rec.quote_match_type,
        confidence_score=rec.confidence_score,
        verification_status=rec.verification_status,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


@router.get("/parameters", response_model=list[HealthParameterItem])
def list_health_parameters(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[HealthParameterItem]:
    seed_health_parameters(db)
    params = db.scalars(select(HealthParameter).order_by(HealthParameter.canonical_name)).all()
    return [HealthParameterItem.model_validate(p) for p in params]


@router.post("/documents/{document_id}/extract", response_model=ExtractionRunResponse)
async def extract_document_endpoint(
    document_id: uuid.UUID,
    request: Request,
    use_llm: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractionRunResponse:
    doc = _get_accessible_document(
        db, document_id=document_id, user_id=current_user.id, require_owner=True
    )
    summary = await run_document_extraction_pipeline(
        db,
        document=doc,
        owner=current_user,
        allow_llm=use_llm,
    )
    log_audit(
        db,
        user_id=current_user.id,
        action="document.extract",
        resource_type="document",
        resource_id=str(doc.id),
        request=request,
    )
    return ExtractionRunResponse(
        document_id=doc.id,
        processing_status=summary.processing_status,
        pages_processed=summary.pages_processed,
        extracted_count=summary.extracted_count,
        verified_count=summary.verified_count,
        pending_review_count=summary.pending_review_count,
        used_llm=summary.used_llm,
        warnings=summary.warnings,
        patient_name_matched=summary.patient_name_matched,
    )


@router.get("/documents/{document_id}/pages", response_model=list[DocumentPageTextItem])
def get_document_pages_text(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentPageTextItem]:
    doc = _get_accessible_document(db, document_id=document_id, user_id=current_user.id)
    pages = db.scalars(
        select(DocumentPage)
        .where(DocumentPage.document_id == doc.id)
        .order_by(DocumentPage.page_number)
    ).all()
    return [
        DocumentPageTextItem(
            page_number=p.page_number,
            extraction_method=p.extraction_method,
            ocr_confidence=p.ocr_confidence,
            native_text=p.native_text,
            ocr_text=p.ocr_text,
            combined_text=p.combined_text,
        )
        for p in pages
    ]


@router.get("", response_model=list[ExtractedRecordItem])
def list_extracted_records(
    document_id: uuid.UUID | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    record_type: str | None = Query(default=None),
    parameter_id: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=200, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ExtractedRecordItem]:
    stmt = (
        select(ExtractedMedicalRecord)
        .options(
            selectinload(ExtractedMedicalRecord.document),
            selectinload(ExtractedMedicalRecord.parameter),
        )
        .where(ExtractedMedicalRecord.user_id == current_user.id)
    )
    if document_id:
        stmt = stmt.where(ExtractedMedicalRecord.document_id == document_id)
    if verification_status and verification_status != "all":
        stmt = stmt.where(ExtractedMedicalRecord.verification_status == verification_status)
    if record_type and record_type != "all":
        stmt = stmt.where(ExtractedMedicalRecord.record_type == record_type)
    if parameter_id and parameter_id != "all":
        stmt = stmt.where(ExtractedMedicalRecord.parameter_id == parameter_id)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                ExtractedMedicalRecord.parameter_name_raw.ilike(pat),
                ExtractedMedicalRecord.source_quote.ilike(pat),
            )
        )

    rows = db.scalars(
        stmt.order_by(desc(ExtractedMedicalRecord.report_date), desc(ExtractedMedicalRecord.created_at)).limit(limit)
    ).all()
    return [_to_record_dto(r) for r in rows]


@router.get("/reviews", response_model=list[ExtractionReviewItem])
def list_extraction_reviews(
    review_status: str = Query(default="open", alias="status"),
    document_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ExtractionReviewItem]:
    stmt = select(ExtractionReview).where(ExtractionReview.user_id == current_user.id)
    if review_status != "all":
        stmt = stmt.where(ExtractionReview.status == review_status)
    if document_id:
        stmt = stmt.where(ExtractionReview.document_id == document_id)

    rows = db.scalars(stmt.order_by(desc(ExtractionReview.created_at))).all()
    doc_ids = {r.document_id for r in rows}
    docs_by_id = {
        d.id: d.title
        for d in db.scalars(select(MedicalDocument).where(MedicalDocument.id.in_(doc_ids))).all()
    } if doc_ids else {}

    return [
        ExtractionReviewItem(
            id=r.id,
            user_id=r.user_id,
            record_id=r.record_id,
            document_id=r.document_id,
            document_title=docs_by_id.get(r.document_id),
            reason_code=r.reason_code,
            severity=r.severity,
            details=r.details,
            status=r.status,
            original_payload=r.original_payload,
            corrected_payload=r.corrected_payload,
            created_at=r.created_at,
            resolved_at=r.resolved_at,
        )
        for r in rows
    ]


@router.patch("/{record_id}", response_model=ExtractedRecordItem)
def correct_extracted_record(
    record_id: uuid.UUID,
    payload: RecordCorrectionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractedRecordItem:
    rec = db.scalar(
        select(ExtractedMedicalRecord)
        .options(
            selectinload(ExtractedMedicalRecord.document),
            selectinload(ExtractedMedicalRecord.parameter),
        )
        .where(
            and_(
                ExtractedMedicalRecord.id == record_id,
                ExtractedMedicalRecord.user_id == current_user.id,
            )
        )
    )
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extracted record not found.")

    before = {
        "parameter_id": rec.parameter_id,
        "parameter_name_raw": rec.parameter_name_raw,
        "value_numeric": rec.value_numeric,
        "value_text": rec.value_text,
        "unit_raw": rec.unit_raw,
        "verification_status": rec.verification_status,
    }

    if "parameter_id" in payload.model_fields_set:
        if payload.parameter_id:
            param = db.get(HealthParameter, payload.parameter_id)
            if not param:
                raise HTTPException(status_code=400, detail="Unknown parameter_id.")
        rec.parameter_id = payload.parameter_id
    if payload.parameter_name_raw is not None:
        rec.parameter_name_raw = payload.parameter_name_raw.strip()
    if "value_numeric" in payload.model_fields_set:
        rec.value_numeric = payload.value_numeric
    if "value_text" in payload.model_fields_set:
        rec.value_text = payload.value_text
    if "unit_raw" in payload.model_fields_set:
        rec.unit_raw = payload.unit_raw
    if "ref_low" in payload.model_fields_set:
        rec.ref_low = payload.ref_low
    if "ref_high" in payload.model_fields_set:
        rec.ref_high = payload.ref_high
    if "abnormal_flag" in payload.model_fields_set:
        rec.abnormal_flag = payload.abnormal_flag
    if "report_date" in payload.model_fields_set:
        rec.report_date = payload.report_date

    # Recompute canonical value if numeric + parameter + unit are available
    if rec.value_numeric is not None and rec.parameter_id and rec.unit_raw:
        param = db.get(HealthParameter, rec.parameter_id)
        if param and param.canonical_unit:
            conv = convert_to_canonical(
                rec.value_numeric, rec.unit_raw, param.id, param.canonical_unit
            )
            if conv:
                rec.value_canonical = conv.value
                rec.unit_canonical = conv.unit

    rec.verification_status = payload.verification_status
    db.add(rec)

    # Resolve open review items attached to this record
    open_reviews = db.scalars(
        select(ExtractionReview).where(
            and_(
                ExtractionReview.record_id == rec.id,
                ExtractionReview.status == "open",
            )
        )
    ).all()
    now = datetime.now(timezone.utc)
    for rev in open_reviews:
        rev.status = "resolved"
        rev.resolved_at = now
        rev.corrected_payload = {
            "before": before,
            "after": payload.model_dump(mode="json"),
        }
        db.add(rev)

    db.commit()
    db.refresh(rec)

    log_audit(
        db,
        user_id=current_user.id,
        action="record.correct",
        resource_type="extracted_record",
        resource_id=str(rec.id),
        request=request,
    )
    return _to_record_dto(rec)


@router.post("/reviews/{review_id}/resolve", response_model=ExtractionReviewItem)
def resolve_review_item(
    review_id: uuid.UUID,
    payload: ReviewResolveRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractionReviewItem:
    rev = db.scalar(
        select(ExtractionReview).where(
            and_(
                ExtractionReview.id == review_id,
                ExtractionReview.user_id == current_user.id,
            )
        )
    )
    if not rev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review item not found.")

    if rev.record_id:
        rec = db.get(ExtractedMedicalRecord, rev.record_id)
        if rec:
            rec.verification_status = "verified" if payload.action == "confirm" else "rejected"
            db.add(rec)

    rev.status = "resolved"
    rev.resolved_at = datetime.now(timezone.utc)
    rev.corrected_payload = {"action": payload.action, "notes": payload.notes}
    db.add(rev)
    db.commit()
    db.refresh(rev)

    log_audit(
        db,
        user_id=current_user.id,
        action=f"review.{payload.action}",
        resource_type="extraction_review",
        resource_id=str(rev.id),
        request=request,
    )
    return ExtractionReviewItem.model_validate(rev, from_attributes=True)
