import { apiClient } from "./client";

export interface HealthParameterItem {
  id: string;
  canonical_name: string;
  loinc_code: string | null;
  category: string;
  canonical_unit: string | null;
  aliases: string[];
  is_trendable: boolean;
}

export interface ExtractedRecordItem {
  id: string;
  user_id: string;
  document_id: string;
  document_title: string | null;
  original_filename: string | null;
  page_number: number;
  parameter_id: string | null;
  parameter_canonical_name: string | null;
  record_type: string;
  parameter_name_raw: string;
  value_numeric: number | null;
  value_text: string | null;
  comparator: string | null;
  unit_raw: string | null;
  value_canonical: number | null;
  unit_canonical: string | null;
  ref_low: number | null;
  ref_high: number | null;
  ref_range_raw: string | null;
  abnormal_flag: string | null;
  report_date: string | null;
  source_quote: string;
  quote_match_type: string;
  confidence_score: number;
  verification_status: string;
  created_at: string;
  updated_at: string;
}

export interface ExtractionReviewItem {
  id: string;
  user_id: string;
  record_id: string | null;
  document_id: string;
  document_title: string | null;
  reason_code: string;
  severity: string;
  details: string | null;
  status: string;
  original_payload: Record<string, unknown> | null;
  corrected_payload: Record<string, unknown> | null;
  created_at: string;
  resolved_at: string | null;
}

export interface DocumentPageTextItem {
  page_number: number;
  extraction_method: string;
  ocr_confidence: number | null;
  native_text: string | null;
  ocr_text: string | null;
  combined_text: string | null;
}

export interface ExtractionRunResponse {
  document_id: string;
  processing_status: string;
  pages_processed: number;
  extracted_count: number;
  verified_count: number;
  pending_review_count: number;
  used_llm: boolean;
  warnings: string[];
  patient_name_matched: boolean | null;
}

export async function extractDocument(
  documentId: string,
  useLlm = true
): Promise<ExtractionRunResponse> {
  const { data } = await apiClient.post<ExtractionRunResponse>(
    `/records/documents/${documentId}/extract`,
    null,
    { params: { use_llm: useLlm }, timeout: 90000 }
  );
  return data;
}

export async function getDocumentPagesText(
  documentId: string
): Promise<DocumentPageTextItem[]> {
  const { data } = await apiClient.get<DocumentPageTextItem[]>(
    `/records/documents/${documentId}/pages`
  );
  return data;
}

export async function listExtractedRecords(params?: {
  document_id?: string;
  verification_status?: string;
  record_type?: string;
  parameter_id?: string;
  q?: string;
}): Promise<ExtractedRecordItem[]> {
  const { data } = await apiClient.get<ExtractedRecordItem[]>("/records", { params });
  return data;
}

export async function listHealthParameters(): Promise<HealthParameterItem[]> {
  const { data } = await apiClient.get<HealthParameterItem[]>("/records/parameters");
  return data;
}

export async function listExtractionReviews(
  status: "open" | "resolved" | "all" = "open"
): Promise<ExtractionReviewItem[]> {
  const { data } = await apiClient.get<ExtractionReviewItem[]>("/records/reviews", {
    params: { status },
  });
  return data;
}

export async function correctExtractedRecord(
  recordId: string,
  payload: {
    parameter_id?: string | null;
    parameter_name_raw?: string;
    value_numeric?: number | null;
    value_text?: string | null;
    unit_raw?: string | null;
    ref_low?: number | null;
    ref_high?: number | null;
    abnormal_flag?: string | null;
    report_date?: string | null;
    verification_status: "verified" | "rejected" | "pending_review";
  }
): Promise<ExtractedRecordItem> {
  const { data } = await apiClient.patch<ExtractedRecordItem>(
    `/records/${recordId}`,
    payload
  );
  return data;
}

export async function resolveReviewItem(
  reviewId: string,
  action: "confirm" | "reject",
  notes?: string
): Promise<ExtractionReviewItem> {
  const { data } = await apiClient.post<ExtractionReviewItem>(
    `/records/reviews/${reviewId}/resolve`,
    { action, notes }
  );
  return data;
}
