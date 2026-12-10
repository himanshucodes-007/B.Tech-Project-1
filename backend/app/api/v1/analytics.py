from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, select
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import get_current_user
from app.db.models.clinical import ExtractedMedicalRecord, HealthParameter
from app.db.models.user import User
from app.db.seed_parameters import seed_health_parameters
from app.db.session import get_db
from app.schemas.analytics import (
    ComparisonMatrixDTO,
    DashboardSummaryDTO,
    TrendSeriesDTO,
)
from app.services.analytics.comparison import build_comparison_matrix, build_trend_series
from app.services.analytics.dashboard import build_dashboard_summary

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _load_user_lab_records(
    db: Session,
    user_id,
    *,
    include_pending: bool = False,
) -> tuple[list[ExtractedMedicalRecord], dict[str, HealthParameter]]:
    seed_health_parameters(db)
    allowed_statuses = ["verified", "pending_review"] if include_pending else ["verified"]
    records = db.scalars(
        select(ExtractedMedicalRecord)
        .options(selectinload(ExtractedMedicalRecord.document))
        .where(
            and_(
                ExtractedMedicalRecord.user_id == user_id,
                ExtractedMedicalRecord.record_type == "lab_result",
                ExtractedMedicalRecord.verification_status.in_(allowed_statuses),
            )
        )
    ).all()
    params = db.scalars(select(HealthParameter)).all()
    params_by_id = {p.id: p for p in params}
    return list(records), params_by_id


@router.get("/dashboard", response_model=DashboardSummaryDTO)
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummaryDTO:
    data = build_dashboard_summary(db, current_user.id)
    return DashboardSummaryDTO.model_validate(data)


@router.get("/trends", response_model=list[TrendSeriesDTO])
def get_historical_trends(
    parameter_id: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    include_pending: bool = Query(default=False),
    min_points: int = Query(default=1, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TrendSeriesDTO]:
    records, params_by_id = _load_user_lab_records(
        db, current_user.id, include_pending=include_pending
    )
    series = build_trend_series(
        records,
        params_by_id,
        parameter_id=parameter_id,
        date_from=date_from,
        date_to=date_to,
        min_points=min_points,
    )
    return [TrendSeriesDTO.model_validate(s) for s in series]


@router.get("/compare", response_model=ComparisonMatrixDTO)
def compare_medical_reports(
    parameter_ids: list[str] | None = Query(default=None),
    document_ids: list[str] | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    include_pending: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComparisonMatrixDTO:
    records, params_by_id = _load_user_lab_records(
        db, current_user.id, include_pending=include_pending
    )
    matrix = build_comparison_matrix(
        records,
        params_by_id,
        parameter_ids=parameter_ids,
        document_ids=document_ids,
        date_from=date_from,
        date_to=date_to,
    )
    return ComparisonMatrixDTO.model_validate(matrix)
