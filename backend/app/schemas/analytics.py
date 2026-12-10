from datetime import date
import uuid
from pydantic import BaseModel


class TrendPointDTO(BaseModel):
    record_id: uuid.UUID
    date: date
    value: float
    unit: str
    value_raw: float
    unit_raw: str | None = None
    converted: bool
    ref_low: float | None = None
    ref_high: float | None = None
    abnormal_flag: str | None = None
    verification_status: str
    document_id: uuid.UUID
    document_title: str
    page_number: int
    source_quote: str


class TrendDeltaDTO(BaseModel):
    previous_value: float
    latest_value: float
    absolute_change: float
    percentage_change: float | None = None
    direction: str  # increased | decreased | unchanged
    previous_date: date
    latest_date: date


class ExcludedMeasurementDTO(BaseModel):
    parameter_label: str
    reason: str
    count: int


class TrendSeriesDTO(BaseModel):
    parameter_key: str
    parameter_id: str | None = None
    label: str
    category: str
    unit: str
    ref_low: float | None = None
    ref_high: float | None = None
    delta: TrendDeltaDTO | None = None
    interpretation_note: str
    points: list[TrendPointDTO]
    excluded: list[ExcludedMeasurementDTO]


class ComparisonColumnDTO(BaseModel):
    column_key: str
    report_date: date
    document_id: uuid.UUID
    document_title: str


class ComparisonCellDTO(BaseModel):
    column_key: str
    missing: bool
    value: float | None = None
    unit: str | None = None
    value_raw: float | None = None
    unit_raw: str | None = None
    converted: bool = False
    abnormal_flag: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    verification_status: str | None = None
    document_id: uuid.UUID | None = None
    page_number: int | None = None
    source_quote: str | None = None


class ComparisonRowDTO(BaseModel):
    parameter_key: str
    parameter_id: str | None = None
    label: str
    unit: str
    cells: list[ComparisonCellDTO]
    missing_count: int
    latest_vs_previous_abs: float | None = None
    latest_vs_previous_pct: float | None = None
    latest_vs_earliest_abs: float | None = None
    latest_vs_earliest_pct: float | None = None
    direction: str | None = None
    range_status: str  # within_range | out_of_range | range_unavailable
    change_note: str


class ComparisonMatrixDTO(BaseModel):
    columns: list[ComparisonColumnDTO]
    rows: list[ComparisonRowDTO]
    excluded: list[ExcludedMeasurementDTO]
    clinical_disclaimer: str


class AbnormalRecordDTO(BaseModel):
    record_id: uuid.UUID
    parameter_name: str
    value_display: str
    ref_range: str | None = None
    abnormal_flag: str
    report_date: date | None = None
    document_id: uuid.UUID
    document_title: str
    page_number: int


class RecentDocumentDTO(BaseModel):
    id: uuid.UUID
    title: str
    category: str
    document_date: date | None = None
    processing_status: str
    page_count: int


class DashboardSummaryDTO(BaseModel):
    total_documents: int
    total_extracted_parameters: int
    verified_parameters: int
    pending_reviews_count: int
    abnormal_count: int
    recent_reports: list[RecentDocumentDTO]
    abnormal_values: list[AbnormalRecordDTO]
    recent_changes: list[TrendSeriesDTO]
