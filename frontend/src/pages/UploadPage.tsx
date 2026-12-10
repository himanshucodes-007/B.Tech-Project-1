import { useState, type ChangeEvent, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { UploadCloud, FileText, X, Loader2 } from "lucide-react";
import { DOCUMENT_CATEGORIES, uploadDocuments } from "../api/documents";
import { useToast } from "../context/ToastContext";

export function UploadPage() {
  const navigate = useNavigate();
  const { showToast } = useToast();

  const [files, setFiles] = useState<File[]>([]);
  const [category, setCategory] = useState("blood_test");
  const [documentDate, setDocumentDate] = useState("");
  const [title, setTitle] = useState("");
  const [uploading, setUploading] = useState(false);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files || []);
    if (selected.length > 0) {
      setFiles((prev) => [...prev, ...selected]);
    }
  };

  const removeFile = (index: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (files.length === 0) {
      showToast("Select at least one PDF or image file.", "error");
      return;
    }

    setUploading(true);
    try {
      const formData = new FormData();
      files.forEach((f) => formData.append("files", f));
      formData.append("category", category);
      if (documentDate) formData.append("document_date", documentDate);
      if (title.trim()) formData.append("title", title.trim());

      const res = await uploadDocuments(formData);
      if (res.uploaded.length > 0) {
        showToast(
          `Uploaded ${res.uploaded.length} document(s) successfully.`,
          "success"
        );
      }
      if (res.skipped_duplicates.length > 0) {
        showToast(
          `Skipped ${res.skipped_duplicates.length} duplicate file(s).`,
          "info"
        );
      }

      if (res.uploaded.length === 1) {
        navigate(`/documents/${res.uploaded[0].id}`);
      } else {
        navigate("/documents");
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Upload failed. Verify file type (PDF/PNG/JPG/WEBP) and size.";
      showToast(detail, "error");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Upload Medical Records</h2>
        <p className="mt-1 text-sm text-slate-600">
          Upload one or multiple PDF reports, prescriptions, or scanned images. Original files and page boundaries are preserved.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
      >
        <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 px-6 py-10 text-center transition hover:border-brand-500 hover:bg-brand-50/40">
          <UploadCloud className="h-10 w-10 text-brand-600" />
          <span className="mt-3 text-sm font-semibold text-slate-800">
            Click to choose medical documents
          </span>
          <span className="mt-1 text-xs text-slate-500">
            PDF, PNG, JPG, WEBP up to 25 MB per file
          </span>
          <input
            type="file"
            multiple
            accept=".pdf,.png,.jpg,.jpeg,.webp"
            onChange={handleFileChange}
            className="hidden"
          />
        </label>

        {files.length > 0 && (
          <div className="space-y-2">
            <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Selected Files ({files.length})
            </div>
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
              {files.map((file, idx) => (
                <li
                  key={`${file.name}-${idx}`}
                  className="flex items-center justify-between px-3.5 py-2.5 text-sm"
                >
                  <div className="flex items-center gap-2.5 truncate">
                    <FileText className="h-4 w-4 shrink-0 text-brand-600" />
                    <span className="truncate font-medium text-slate-800">{file.name}</span>
                    <span className="text-xs text-slate-400">
                      ({(file.size / 1024).toFixed(1)} KB)
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeFile(idx)}
                    className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-slate-700">Document Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            >
              {DOCUMENT_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">
              Report Date (optional)
            </label>
            <input
              type="date"
              value={documentDate}
              onChange={(e) => setDocumentDate(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">
            Title Override (optional)
          </label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Metropolis Blood Panel June 2026"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={uploading || files.length === 0}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brand-600 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-brand-700 disabled:opacity-50"
        >
          {uploading && <Loader2 className="h-4 w-4 animate-spin" />}
          {uploading ? "Uploading & Rendering Pages..." : "Upload Medical Documents"}
        </button>
      </form>
    </div>
  );
}
