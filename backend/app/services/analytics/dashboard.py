from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.clinical import ExtractedMedicalRecord, ExtractionReview, HealthParameter
from app.db.models.document import MedicalDocument
from app.db.seed_parameters import seed_health_parameters
from app.services.analytics.comparison import build_trend_series


def build_dashboard_summary(db: Session, user_id) -> dict:
    """Aggregate all Module 7 dashboard KPIs directly from validated PostgreSQL records."""
    seed_health_parameters(db)

    total_docs = db.scalar(
        select(func.count(MedicalDocument.id)).where(MedicalDocument.user_id == user_id)
    ) or 0

    recent_docs = db.scalars(
        select(MedicalDocument)
        .where(MedicalDocument.user_id == user_id)
        .order_by(desc(MedicalDocument.document_date), desc(MedicalDocument.uploaded_at))
        .limit(5)
    ).all()

    all_records = db.scalars(
        select(ExtractedMedicalRecord)
        .options(selectinload(ExtractedMedicalRecord.document))
        .where(
            and_(
                ExtractedMedicalRecord.user_id == user_id,
                ExtractedMedicalRecord.verification_status != "rejected",
            )
        )
        .order_by(desc(ExtractedMedicalRecord.report_date), desc(ExtractedMedicalRecord.created_at))
    ).all()

    verified_count = sum(1 for r in all_records if r.verification_status == "verified")
    pending_reviews = db.scalar(
        select(func.count(ExtractionReview.id)).where(
            and_(ExtractionReview.user_id == user_id, ExtractionReview.status == "open")
        )
    ) or 0

    abnormal_records = [
        r for r in all_records if r.abnormal_flag and r.abnormal_flag.upper() in {"H", "L", "HH", "LL", "HIGH", "LOW", "ABNORMAL", "A"}
    ]

    abnormal_values = []
    for r in abnormal_records[:10]:
        val_disp = (
            f"{r.comparator or ''}{r.value_numeric} {r.unit_raw or ''}".strip()
            if r.value_numeric is not None
            else (r.value_text or "—")
        )
        ref_disp = (
            f"{r.ref_low}–{r.ref_high}"
            if r.ref_low is not None and r.ref_high is not None
            else r.ref_range_raw
        )
        abnormal_values.append(
            {
                "record_id": r.id,
                "parameter_name": r.parameter_name_raw,
                "value_display": val_disp,
                "ref_range": ref_disp,
                "abnormal_flag": r.abnormal_flag or "A",
                "report_date": r.report_date or (r.document.document_date if r.document else None),
                "document_id": r.document_id,
                "document_title": r.document.title if r.document else "Document",
                "page_number": r.page_number,
            }
        )

    params = db.scalars(select(HealthParameter)).all()
    params_by_id = {p.id: p for p in params}
    verified_only = [r for r in all_records if r.verification_status == "verified"]
    trend_source = verified_only if verified_only else all_records
    trends = build_trend_series(trend_source, params_by_id, min_points=2)[:6]

    return {
        "total_documents": total_docs,
        "total_extracted_parameters": len(all_records),
        "verified_parameters": verified_count,
        "pending_reviews_count": pending_reviews,
        "abnormal_count": len(abnormal_records),
        "recent_reports": [
            {
                "id": d.id,
                "title": d.title,
                "category": d.category,
                "document_date": d.document_date,
                "processing_status": d.processing_status,
                "page_count": d.page_count,
            }
            for d in recent_docs
        ],
        "abnormal_values": abnormal_values,
        "recent_changes": trends,
    }
