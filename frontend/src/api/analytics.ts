import { apiClient } from "./client";

export interface TrendPoint {
  record_id: string;
  date: string;
  value: number;
  unit: string;
  value_raw: number;
  unit_raw: string | null;
  converted: boolean;
  ref_low: number | null;
  ref_high: number | null;
  abnormal_flag: string | null;
  verification_status: string;
  document_id: string;
  document_title: string;
  page_number: number;
  source_quote: string;
}

export interface TrendDelta {
  previous_value: number;
  latest_value: number;
  absolute_change: number;
  percentage_change: number | null;
  direction: "increased" | "decreased" | "unchanged";
  previous_date: string;
  latest_date: string;
}

export interface ExcludedMeasurement {
  parameter_label: string;
  reason: string;
  count: number;
}

export interface TrendSeries {
  parameter_key: string;
  parameter_id: string | null;
  label: string;
  category: string;
  unit: string;
  ref_low: number | null;
  ref_high: number | null;
  delta: TrendDelta | null;
  interpretation_note: string;
  points: TrendPoint[];
  excluded: ExcludedMeasurement[];
}

export interface ComparisonColumn {
  column_key: string;
  report_date: string;
  document_id: string;
  document_title: string;
}

export interface ComparisonCell {
  column_key: string;
  missing: boolean;
  value: number | null;
  unit: string | null;
  value_raw: number | null;
  unit_raw: string | null;
  converted: boolean;
  abnormal_flag: string | null;
  ref_low: number | null;
  ref_high: number | null;
  verification_status: string | null;
  document_id: string | null;
  page_number: number | null;
  source_quote: string | null;
}

export interface ComparisonRow {
  parameter_key: string;
  parameter_id: string | null;
  label: string;
  unit: string;
  cells: ComparisonCell[];
  missing_count: number;
  latest_vs_previous_abs: number | null;
  latest_vs_previous_pct: number | null;
  latest_vs_earliest_abs: number | null;
  latest_vs_earliest_pct: number | null;
  direction: string | null;
  range_status: string;
  change_note: string;
}

export interface ComparisonMatrix {
  columns: ComparisonColumn[];
  rows: ComparisonRow[];
  excluded: ExcludedMeasurement[];
  clinical_disclaimer: string;
}

export interface DashboardSummary {
  total_documents: number;
  total_extracted_parameters: number;
  verified_parameters: number;
  pending_reviews_count: number;
  abnormal_count: number;
  recent_reports: {
    id: string;
    title: string;
    category: string;
    document_date: string | null;
    processing_status: string;
    page_count: number;
  }[];
  abnormal_values: {
    record_id: string;
    parameter_name: string;
    value_display: string;
    ref_range: string | null;
    abnormal_flag: string;
    report_date: string | null;
    document_id: string;
    document_title: string;
    page_number: number;
  }[];
  recent_changes: TrendSeries[];
}

export async function fetchDashboardSummary(): Promise<DashboardSummary> {
  const { data } = await apiClient.get<DashboardSummary>("/analytics/dashboard");
  return data;
}

export async function fetchTrends(params?: {
  parameter_id?: string;
  date_from?: string;
  date_to?: string;
  include_pending?: boolean;
  min_points?: number;
}): Promise<TrendSeries[]> {
  const { data } = await apiClient.get<TrendSeries[]>("/analytics/trends", { params });
  return data;
}

export async function fetchComparisonMatrix(params?: {
  parameter_ids?: string[];
  document_ids?: string[];
  date_from?: string;
  date_to?: string;
  include_pending?: boolean;
}): Promise<ComparisonMatrix> {
  const search = new URLSearchParams();
  if (params?.date_from) search.set("date_from", params.date_from);
  if (params?.date_to) search.set("date_to", params.date_to);
  if (params?.include_pending !== undefined) {
    search.set("include_pending", String(params.include_pending));
  }
  params?.parameter_ids?.forEach((p) => search.append("parameter_ids", p));
  params?.document_ids?.forEach((d) => search.append("document_ids", d));

  const { data } = await apiClient.get<ComparisonMatrix>(`/analytics/compare?${search.toString()}`);
  return data;
}
