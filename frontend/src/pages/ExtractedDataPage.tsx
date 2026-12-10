import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Edit3,
  ExternalLink,
  Loader2,
  Search,
  ShieldAlert,
  X,
  XCircle,
} from "lucide-react";
import {
  correctExtractedRecord,
  listExtractedRecords,
  listExtractionReviews,
  listHealthParameters,
  resolveReviewItem,
  type ExtractedRecordItem,
  type ExtractionReviewItem,
  type HealthParameterItem,
} from "../api/records";
import { useToast } from "../context/ToastContext";

export function ExtractedDataPage() {
  const { showToast } = useToast();
  const [tab, setTab] = useState<"records" | "reviews">("records");
  const [records, setRecords] = useState<ExtractedRecordItem[]>([]);
  const [reviews, setReviews] = useState<ExtractionReviewItem[]>([]);
  const [parameters, setParameters] = useState<HealthParameterItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [statusFilter, setStatusFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<ExtractedRecordItem | null>(null);

  // Edit form state
  const [editParamId, setEditParamId] = useState("");
  const [editParamName, setEditParamName] = useState("");
  const [editValNum, setEditValNum] = useState("");
  const [editValText, setEditValText] = useState("");
  const [editUnit, setEditUnit] = useState("");
  const [editRefLow, setEditRefLow] = useState("");
  const [editRefHigh, setEditRefHigh] = useState("");
  const [editDate, setEditDate] = useState("");
  const [editStatus, setEditStatus] = useState<"verified" | "rejected" | "pending_review">("verified");
  const [saving, setSaving] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [recs, revs, params] = await Promise.all([
        listExtractedRecords({
          verification_status: statusFilter !== "all" ? statusFilter : undefined,
          q: query.trim() || undefined,
        }),
        listExtractionReviews("open"),
        listHealthParameters(),
      ]);
      setRecords(recs);
      setReviews(revs);
      setParameters(params);
    } catch {
      showToast("Failed to load extracted records.", "error");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, query, showToast]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const openEditor = (rec: ExtractedRecordItem) => {
    setEditing(rec);
    setEditParamId(rec.parameter_id || "");
    setEditParamName(rec.parameter_name_raw);
    setEditValNum(rec.value_numeric !== null ? String(rec.value_numeric) : "");
    setEditValText(rec.value_text || "");
    setEditUnit(rec.unit_raw || "");
    setEditRefLow(rec.ref_low !== null ? String(rec.ref_low) : "");
    setEditRefHigh(rec.ref_high !== null ? String(rec.ref_high) : "");
    setEditDate(rec.report_date || "");
    setEditStatus(
      rec.verification_status === "rejected" ? "rejected" : "verified"
    );
  };

  const handleSaveCorrection = async (e: FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSaving(true);
    try {
      await correctExtractedRecord(editing.id, {
        parameter_id: editParamId || null,
        parameter_name_raw: editParamName.trim(),
        value_numeric: editValNum.trim() !== "" ? Number(editValNum) : null,
        value_text: editValText.trim() || null,
        unit_raw: editUnit.trim() || null,
        ref_low: editRefLow.trim() !== "" ? Number(editRefLow) : null,
        ref_high: editRefHigh.trim() !== "" ? Number(editRefHigh) : null,
        report_date: editDate || null,
        verification_status: editStatus,
      });
      showToast("Record updated and verified.", "success");
      setEditing(null);
      await loadAll();
    } catch {
      showToast("Failed to save correction.", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleResolveReview = async (reviewId: string, action: "confirm" | "reject") => {
    try {
      await resolveReviewItem(reviewId, action);
      showToast(
        action === "confirm" ? "Extraction confirmed." : "Extraction rejected.",
        "success"
      );
      await loadAll();
    } catch {
      showToast("Failed to resolve review item.", "error");
    }
  };

  const statusBadge = (status: string) => {
    if (status === "verified") {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
          <CheckCircle2 className="h-3.5 w-3.5" /> Verified
        </span>
      );
    }
    if (status === "rejected") {
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700">
          <XCircle className="h-3.5 w-3.5" /> Rejected
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800">
        <AlertTriangle className="h-3.5 w-3.5" /> Pending Review
      </span>
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">
            Extracted Medical Information &amp; Verification
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Every extracted value is checked against the original page text via the Quote Gate. Uncertain items require review before counting as verified facts.
          </p>
        </div>

        <div className="flex rounded-lg bg-slate-200/70 p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => setTab("records")}
            className={`rounded-md px-3.5 py-1.5 ${
              tab === "records" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            Extracted Records ({records.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("reviews")}
            className={`rounded-md px-3.5 py-1.5 ${
              tab === "reviews" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            Pending Reviews ({reviews.length})
          </button>
        </div>
      </div>

      {tab === "records" ? (
        <>
          <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-3">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search parameter or source quote..."
                className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-500 focus:outline-none"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            >
              <option value="all">All Verification Statuses</option>
              <option value="verified">Verified Only</option>
              <option value="pending_review">Pending Review</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>

          {loading ? (
            <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-16 text-sm text-slate-500">
              <Loader2 className="mr-2 h-5 w-5 animate-spin text-brand-600" />
              Loading extracted records...
            </div>
          ) : records.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white p-12 text-center">
              <p className="text-sm font-medium text-slate-700">No extracted records yet.</p>
              <p className="mt-1 text-xs text-slate-500">
                Open any uploaded document and click &ldquo;Extract Medical Data&rdquo; to populate structured records.
              </p>
              <Link
                to="/documents"
                className="mt-4 inline-block rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white"
              >
                Go to Documents
              </Link>
            </div>
          ) : (
            <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-sm">
                  <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Parameter</th>
                      <th className="px-4 py-3">Measured Value</th>
                      <th className="px-4 py-3">Ref Range / Flag</th>
                      <th className="px-4 py-3">Date &amp; Source</th>
                      <th className="px-4 py-3">Verification</th>
                      <th className="px-4 py-3 text-right">Edit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {records.map((rec) => (
                      <tr key={rec.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          <div className="font-semibold text-slate-900">
                            {rec.parameter_canonical_name || rec.parameter_name_raw}
                          </div>
                          {rec.parameter_canonical_name &&
                            rec.parameter_canonical_name.toLowerCase() !==
                              rec.parameter_name_raw.toLowerCase() && (
                              <div className="text-xs text-slate-500">
                                Written: {rec.parameter_name_raw}
                              </div>
                            )}
                          <div className="mt-1 max-w-xs truncate font-mono text-[11px] text-slate-400" title={rec.source_quote}>
                            &ldquo;{rec.source_quote}&rdquo;
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-semibold text-slate-900">
                            {rec.comparator ? `${rec.comparator} ` : ""}
                            {rec.value_numeric !== null ? rec.value_numeric : rec.value_text || "—"}{" "}
                            <span className="font-normal text-slate-600">{rec.unit_raw || ""}</span>
                          </div>
                          {rec.value_canonical !== null &&
                            rec.unit_canonical &&
                            rec.unit_canonical !== rec.unit_raw && (
                              <div className="text-xs text-slate-500">
                                Canonical: {rec.value_canonical} {rec.unit_canonical}
                              </div>
                            )}
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-600">
                          <div>
                            {rec.ref_low !== null && rec.ref_high !== null
                              ? `${rec.ref_low} – ${rec.ref_high}`
                              : rec.ref_range_raw || "—"}
                          </div>
                          {rec.abnormal_flag && (
                            <span className="mt-1 inline-block rounded bg-rose-100 px-1.5 py-0.5 text-[11px] font-semibold text-rose-800">
                              Flag: {rec.abnormal_flag}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <div className="text-slate-700">{rec.report_date || "Undated"}</div>
                          <Link
                            to={`/documents/${rec.document_id}?page=${rec.page_number}`}
                            className="mt-0.5 inline-flex items-center gap-1 font-medium text-brand-600 hover:underline"
                          >
                            {rec.document_title || "Document"} (p. {rec.page_number})
                            <ExternalLink className="h-3 w-3" />
                          </Link>
                        </td>
                        <td className="px-4 py-3">
                          {statusBadge(rec.verification_status)}
                          <div className="mt-1 text-[11px] text-slate-400">
                            Quote: {rec.quote_match_type}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => openEditor(rec)}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                          >
                            <Edit3 className="h-3.5 w-3.5" />
                            Review / Edit
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      ) : (
        <div className="space-y-3">
          {reviews.length === 0 ? (
            <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
              All extraction reviews are resolved.
            </div>
          ) : (
            reviews.map((rev) => (
              <div
                key={rev.id}
                className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-amber-200 bg-white p-5 shadow-sm"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <ShieldAlert className="h-4 w-4 text-amber-600" />
                    <span className="text-sm font-semibold text-slate-900">
                      {rev.reason_code.replace(/_/g, " ")}
                    </span>
                    <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold uppercase text-amber-900">
                      {rev.severity}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600">{rev.details}</p>
                  <Link
                    to={`/documents/${rev.document_id}`}
                    className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
                  >
                    Open {rev.document_title || "Document"}
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleResolveReview(rev.id, "confirm")}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    Confirm Valid
                  </button>
                  <button
                    type="button"
                    onClick={() => handleResolveReview(rev.id, "reject")}
                    className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {/* Manual Correction Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-lg rounded-xl bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-semibold text-slate-900">
                Verify or Correct Extracted Record
              </h3>
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
              <div className="font-semibold text-slate-700">Source Quote (Page {editing.page_number}):</div>
              <div className="mt-1 font-mono">{editing.source_quote}</div>
            </div>

            <form onSubmit={handleSaveCorrection} className="mt-4 space-y-3 text-sm">
              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Canonical Health Parameter
                </label>
                <select
                  value={editParamId}
                  onChange={(e) => setEditParamId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="">Unmapped / Custom</option>
                  {parameters.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.canonical_name} ({p.canonical_unit || "—"})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Parameter Name (as written)
                </label>
                <input
                  type="text"
                  required
                  value={editParamName}
                  onChange={(e) => setEditParamName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Numeric Value</label>
                  <input
                    type="number"
                    step="any"
                    value={editValNum}
                    onChange={(e) => setEditValNum(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Text Value</label>
                  <input
                    type="text"
                    value={editValText}
                    onChange={(e) => setEditValText(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Unit</label>
                  <input
                    type="text"
                    value={editUnit}
                    onChange={(e) => setEditUnit(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Ref Low</label>
                  <input
                    type="number"
                    step="any"
                    value={editRefLow}
                    onChange={(e) => setEditRefLow(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Ref High</label>
                  <input
                    type="number"
                    step="any"
                    value={editRefHigh}
                    onChange={(e) => setEditRefHigh(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Report Date</label>
                  <input
                    type="date"
                    value={editDate}
                    onChange={(e) => setEditDate(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Verification Decision
                </label>
                <select
                  value={editStatus}
                  onChange={(e) =>
                    setEditStatus(e.target.value as "verified" | "rejected" | "pending_review")
                  }
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="verified">Mark as Verified</option>
                  <option value="rejected">Reject (Exclude from Analytics)</option>
                  <option value="pending_review">Keep Pending Review</option>
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setEditing(null)}
                  className="rounded-lg border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-brand-600 px-4 py-2 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
                >
                  {saving ? "Saving..." : "Save & Apply"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
