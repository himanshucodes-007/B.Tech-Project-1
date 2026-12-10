import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Loader2,
  Share2,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  fetchOriginalFileBlobUrl,
  fetchPagePreviewBlobUrl,
  getDocumentDetail,
  listDocumentShares,
  revokeDocumentShare,
  shareDocument,
  type DocumentDetail,
  type DocumentShareItem,
} from "../api/documents";
import {
  extractDocument,
  getDocumentPagesText,
  listExtractedRecords,
  type DocumentPageTextItem,
  type ExtractedRecordItem,
} from "../api/records";
import { useToast } from "../context/ToastContext";

export function DocumentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const { showToast } = useToast();

  const initialPage = Math.max(1, Number(searchParams.get("page") || "1"));
  const highlightQuote = (searchParams.get("quote") || "").trim().toLowerCase();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [pageNumber, setPageNumber] = useState(initialPage);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [shares, setShares] = useState<DocumentShareItem[]>([]);
  const [shareEmail, setShareEmail] = useState("");
  const [sharing, setSharing] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [pageTexts, setPageTexts] = useState<DocumentPageTextItem[]>([]);
  const [docRecords, setDocRecords] = useState<ExtractedRecordItem[]>([]);

  const loadDetail = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    try {
      const [detail, texts, recs] = await Promise.all([
        getDocumentDetail(id),
        getDocumentPagesText(id).catch(() => []),
        listExtractedRecords({ document_id: id }).catch(() => []),
      ]);
      setDoc(detail);
      setPageTexts(texts);
      setDocRecords(recs);
      setPageNumber((prev) => Math.min(Math.max(1, prev), detail.page_count));
      if (!detail.is_shared_with_me) {
        const shareList = await listDocumentShares(id);
        setShares(shareList);
      }
    } catch {
      showToast("Failed to load document details.", "error");
    } finally {
      setLoading(false);
    }
  }, [id, showToast]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  useEffect(() => {
    if (!doc) return;
    let revoked = false;
    let createdUrl: string | null = null;
    setLoadingPreview(true);
    fetchPagePreviewBlobUrl(doc.id, pageNumber)
      .then((url) => {
        if (revoked) {
          URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setPreviewUrl(url);
      })
      .catch(() => {
        setPreviewUrl(null);
      })
      .finally(() => {
        if (!revoked) setLoadingPreview(false);
      });

    return () => {
      revoked = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [doc, pageNumber]);

  const changePage = (next: number) => {
    if (!doc) return;
    const bounded = Math.min(Math.max(1, next), doc.page_count);
    setPageNumber(bounded);
    setSearchParams({ page: String(bounded) });
  };

  const handleOpenOriginal = async () => {
    if (!doc) return;
    try {
      const blobUrl = await fetchOriginalFileBlobUrl(doc.id);
      window.open(blobUrl, "_blank", "noopener,noreferrer");
    } catch {
      showToast("Unable to open original document.", "error");
    }
  };

  const handleShare = async (e: FormEvent) => {
    e.preventDefault();
    if (!doc || !shareEmail.trim()) return;
    setSharing(true);
    try {
      const item = await shareDocument(doc.id, { target_email: shareEmail.trim() });
      setShares((prev) => [...prev.filter((s) => s.id !== item.id), item]);
      setShareEmail("");
      showToast(`Shared read access with ${item.shared_with_email}.`, "success");
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Could not share document.";
      showToast(detail, "error");
    } finally {
      setSharing(false);
    }
  };

  const handleRevokeShare = async (shareId: string) => {
    if (!doc) return;
    try {
      await revokeDocumentShare(doc.id, shareId);
      setShares((prev) => prev.filter((s) => s.id !== shareId));
      showToast("Share revoked.", "success");
    } catch {
      showToast("Failed to revoke share.", "error");
    }
  };

  const handleExtract = async () => {
    if (!doc) return;
    setExtracting(true);
    try {
      const res = await extractDocument(doc.id, true);
      if (res.processing_status === "ocr_unavailable") {
        showToast(
          res.warnings[0] || "Tesseract OCR is not installed for scanned image text extraction.",
          "error"
        );
      } else {
        showToast(
          `Extracted ${res.extracted_count} record(s): ${res.verified_count} verified, ${res.pending_review_count} pending review.`,
          "success"
        );
      }
      await loadDetail();
    } catch {
      showToast("Extraction failed.", "error");
    } finally {
      setExtracting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-sm text-slate-500">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-brand-600" />
        Loading document...
      </div>
    );
  }

  if (!doc) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-sm text-slate-600">Document not found or access denied.</p>
        <Link to="/documents" className="mt-3 inline-block text-sm font-medium text-brand-600">
          Back to Documents
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link
            to="/documents"
            className="rounded-lg border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-50"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div>
            <h2 className="text-xl font-bold text-slate-900">{doc.title}</h2>
            <p className="text-xs text-slate-500">
              {doc.original_filename} · {doc.page_count} page(s) · Category:{" "}
              {doc.category.replace(/_/g, " ")}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!doc.is_shared_with_me && (
            <button
              type="button"
              onClick={handleExtract}
              disabled={extracting}
              className="inline-flex items-center gap-2 rounded-lg bg-brand-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
            >
              {extracting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              {extracting ? "Extracting..." : "Extract Medical Data"}
            </button>
          )}
          <button
            type="button"
            onClick={handleOpenOriginal}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <ExternalLink className="h-4 w-4" />
            Open Original File
          </button>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Page Preview Panel */}
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <span className="text-sm font-semibold text-slate-800">
              Page {pageNumber} of {doc.page_count}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => changePage(pageNumber - 1)}
                disabled={pageNumber <= 1}
                className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50 disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => changePage(pageNumber + 1)}
                disabled={pageNumber >= doc.page_count}
                className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50 disabled:opacity-40"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="flex min-h-[420px] items-center justify-center rounded-lg bg-slate-100 p-4">
            {loadingPreview ? (
              <Loader2 className="h-6 w-6 animate-spin text-brand-600" />
            ) : previewUrl ? (
              <img
                src={previewUrl}
                alt={`${doc.title} page ${pageNumber}`}
                className="max-h-[720px] rounded border border-slate-200 bg-white shadow-sm"
              />
            ) : (
              <p className="text-sm text-slate-500">Preview unavailable for this page.</p>
            )}
          </div>

          {(() => {
            const currentText = pageTexts.find((p) => p.page_number === pageNumber);
            if (!currentText || !currentText.combined_text) return null;
            return (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                <div className="flex items-center justify-between text-xs font-semibold text-slate-700">
                  <span>Extracted Page {pageNumber} Text ({currentText.extraction_method})</span>
                  {currentText.ocr_confidence !== null && (
                    <span className="text-slate-500">
                      Confidence: {Math.round(currentText.ocr_confidence * 100)}%
                    </span>
                  )}
                </div>
                <div className="mt-2 max-h-56 overflow-y-auto space-y-0.5 font-mono text-xs text-slate-700">
                  {currentText.combined_text.split("\n").map((ln, idx) => {
                    const matched =
                      highlightQuote.length >= 4 &&
                      ln.toLowerCase().includes(highlightQuote.slice(0, 40));
                    return (
                      <div
                        key={idx}
                        className={
                          matched
                            ? "rounded bg-yellow-200/80 px-1.5 py-0.5 font-semibold text-slate-900"
                            : "whitespace-pre-wrap"
                        }
                      >
                        {ln || " "}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })()}
        </div>

        {/* Metadata & Sharing Panel */}
        <div className="space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                Extracted Parameters ({docRecords.length})
              </h3>
              <Link to="/extracted" className="text-xs font-semibold text-brand-600 hover:underline">
                Review All
              </Link>
            </div>
            {docRecords.length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">
                Click &ldquo;Extract Medical Data&rdquo; above to parse structured values from this document.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-100 text-xs">
                {docRecords.slice(0, 8).map((r) => (
                  <li key={r.id} className="flex items-center justify-between py-2">
                    <div>
                      <div className="font-semibold text-slate-800">
                        {r.parameter_canonical_name || r.parameter_name_raw}
                      </div>
                      <div className="text-slate-500">p. {r.page_number} · {r.verification_status}</div>
                    </div>
                    <div className="font-semibold text-slate-900">
                      {r.value_numeric !== null ? r.value_numeric : r.value_text} {r.unit_raw || ""}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900">Document Metadata</h3>
            <dl className="mt-3 space-y-2.5 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Document ID</dt>
                <dd className="truncate font-mono text-slate-700">{doc.id}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Report Date</dt>
                <dd className="font-medium text-slate-800">{doc.document_date || "Not set"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Status</dt>
                <dd className="font-medium text-slate-800">{doc.processing_status}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">SHA-256</dt>
                <dd className="truncate font-mono text-slate-600" title={doc.sha256}>
                  {doc.sha256.slice(0, 16)}...
                </dd>
              </div>
            </dl>
          </div>

          {!doc.is_shared_with_me && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center gap-2">
                <Share2 className="h-4 w-4 text-brand-600" />
                <h3 className="text-sm font-semibold text-slate-900">Share Read Access</h3>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Grant another registered user read-only access to this document.
              </p>

              <form onSubmit={handleShare} className="mt-3 flex gap-2">
                <input
                  type="email"
                  required
                  value={shareEmail}
                  onChange={(e) => setShareEmail(e.target.value)}
                  placeholder="clinician@example.com"
                  className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs focus:border-brand-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={sharing}
                  className="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
                >
                  Share
                </button>
              </form>

              {shares.length > 0 && (
                <ul className="mt-4 divide-y divide-slate-100 text-xs">
                  {shares.map((s) => (
                    <li key={s.id} className="flex items-center justify-between py-2">
                      <span className="truncate text-slate-700">{s.shared_with_email}</span>
                      <button
                        type="button"
                        onClick={() => handleRevokeShare(s.id)}
                        className="text-rose-600 hover:text-rose-800"
                        title="Revoke access"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
