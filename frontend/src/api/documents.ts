import { apiClient } from "./client";

export interface DocumentSummary {
  id: string;
  user_id: string;
  title: string;
  category: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  page_count: number;
  document_date: string | null;
  date_source: string | null;
  processing_status: string;
  uploaded_at: string;
  is_shared_with_me: boolean;
  owner_email: string | null;
}

export interface DocumentPageInfo {
  id: string;
  page_number: number;
  extraction_method: string;
  ocr_confidence: number | null;
  has_preview: boolean;
}

export interface DocumentDetail extends DocumentSummary {
  sha256: string;
  pages: DocumentPageInfo[];
}

export interface MultiUploadResponse {
  uploaded: DocumentSummary[];
  skipped_duplicates: { filename: string; existing_document_id: string; reason: string }[];
}

export interface DocumentShareItem {
  id: string;
  document_id: string;
  shared_with_user_id: string;
  shared_with_email: string;
  permission: string;
  expires_at: string | null;
  created_at: string;
}

export const DOCUMENT_CATEGORIES = [
  { value: "blood_test", label: "Blood Test" },
  { value: "lab_report", label: "Laboratory Report" },
  { value: "prescription", label: "Prescription" },
  { value: "medical_summary", label: "Medical Summary" },
  { value: "scanned_document", label: "Scanned Document" },
  { value: "imaging", label: "Imaging Report" },
  { value: "other", label: "Other" },
];

export async function listDocuments(params?: {
  q?: string;
  category?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
  include_shared?: boolean;
}): Promise<DocumentSummary[]> {
  const { data } = await apiClient.get<DocumentSummary[]>("/documents", { params });
  return data;
}

export async function getDocumentDetail(id: string): Promise<DocumentDetail> {
  const { data } = await apiClient.get<DocumentDetail>(`/documents/${id}`);
  return data;
}

export async function uploadDocuments(formData: FormData): Promise<MultiUploadResponse> {
  const { data } = await apiClient.post<MultiUploadResponse>("/documents/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" },
    timeout: 60000,
  });
  return data;
}

export async function deleteDocument(id: string): Promise<void> {
  await apiClient.delete(`/documents/${id}`);
}

export async function fetchPagePreviewBlobUrl(documentId: string, pageNumber: number): Promise<string> {
  const { data } = await apiClient.get<Blob>(`/documents/${documentId}/pages/${pageNumber}/preview`, {
    responseType: "blob",
  });
  return URL.createObjectURL(data);
}

export async function fetchOriginalFileBlobUrl(documentId: string): Promise<string> {
  const { data } = await apiClient.get<Blob>(`/documents/${documentId}/file`, {
    responseType: "blob",
  });
  return URL.createObjectURL(data);
}

export async function listDocumentShares(documentId: string): Promise<DocumentShareItem[]> {
  const { data } = await apiClient.get<DocumentShareItem[]>(`/documents/${documentId}/shares`);
  return data;
}

export async function shareDocument(
  documentId: string,
  payload: { target_email: string; permission?: string }
): Promise<DocumentShareItem> {
  const { data } = await apiClient.post<DocumentShareItem>(`/documents/${documentId}/share`, payload);
  return data;
}

export async function revokeDocumentShare(documentId: string, shareId: string): Promise<void> {
  await apiClient.delete(`/documents/${documentId}/shares/${shareId}`);
}
