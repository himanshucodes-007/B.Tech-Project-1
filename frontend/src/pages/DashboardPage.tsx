import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  CheckCircle2,
  AlertTriangle,
  Database,
  FileText,
  Activity,
  Clock,
  RefreshCw,
  Upload,
  ExternalLink,
  TrendingUp,
  TrendingDown,
} from "lucide-react";
import { fetchHealth, type HealthResponse } from "../api/client";
import { fetchDashboardSummary, type DashboardSummary } from "../api/analytics";

export function DashboardPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [selectedTrendKey, setSelectedTrendKey] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [healthData, dash] = await Promise.all([
        fetchHealth(),
        fetchDashboardSummary(),
      ]);
      setHealth(healthData);
      setSummary(dash);
      if (dash.recent_changes.length > 0) {
        setSelectedTrendKey((prev) =>
          prev && dash.recent_changes.some((s) => s.parameter_key === prev)
            ? prev
            : dash.recent_changes[0].parameter_key
        );
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load dashboard data from backend."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const kpis = [
    {
      label: "Uploaded Documents",
      value: String(summary?.total_documents ?? 0),
      note: "Preserved with page boundaries",
      icon: FileText,
    },
    {
      label: "Extracted Parameters",
      value: String(summary?.total_extracted_parameters ?? 0),
      note: `${summary?.verified_parameters ?? 0} verified by Quote Gate`,
      icon: Activity,
    },
    {
      label: "Abnormal Flags",
      value: String(summary?.abnormal_count ?? 0),
      note: "Flagged by source lab reports",
      icon: AlertTriangle,
    },
    {
      label: "Pending Reviews",
      value: String(summary?.pending_reviews_count ?? 0),
      note: "Awaiting human confirmation",
      icon: Clock,
    },
  ];

  const activeTrend =
    summary?.recent_changes.find((s) => s.parameter_key === selectedTrendKey) ||
    summary?.recent_changes[0] ||
    null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Health Analytics Dashboard</h2>
          <p className="mt-1 text-sm text-slate-600">
            Overview of uploaded medical records, verified lab parameters, abnormal flags, and historical trends.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/compare"
            className="rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            Compare Reports
          </Link>
          <Link
            to="/upload"
            className="inline-flex items-center gap-2 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-brand-700"
          >
            <Upload className="h-4 w-4" />
            Upload Record
          </Link>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map(({ label, value, note, icon: Icon }) => (
          <div
            key={label}
            className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-slate-500">{label}</span>
              <Icon className="h-4 w-4 text-brand-600" />
            </div>
            <div className="mt-2 text-2xl font-bold text-slate-900">{value}</div>
            <div className="mt-1 text-xs text-slate-500">{note}</div>
          </div>
        ))}
      </div>

      {/* Trends + Recent Changes */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                Historical Parameter Trend
              </h3>
              <p className="text-xs text-slate-500">
                Validated longitudinal series across reports
              </p>
            </div>
            {summary && summary.recent_changes.length > 0 && (
              <select
                value={selectedTrendKey}
                onChange={(e) => setSelectedTrendKey(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium"
              >
                {summary.recent_changes.map((s) => (
                  <option key={s.parameter_key} value={s.parameter_key}>
                    {s.label} ({s.unit})
                  </option>
                ))}
              </select>
            )}
          </div>

          {!activeTrend ? (
            <div className="flex h-56 items-center justify-center text-center text-xs text-slate-500">
              Upload and extract at least two dated lab reports for the same parameter to visualize historical trends.
            </div>
          ) : (
            <div className="mt-4 h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={activeTrend.points}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} domain={["auto", "auto"]} />
                  <Tooltip
                    formatter={(val: number) => [`${val} ${activeTrend.unit}`, activeTrend.label]}
                  />
                  <Line
                    type="monotone"
                    dataKey="value"
                    stroke="#2563eb"
                    strokeWidth={2.5}
                    dot={{ r: 4, fill: "#2563eb" }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Recent Parameter Changes */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-slate-900">Recent Changes</h3>
            <Link to="/analytics" className="text-xs font-semibold text-brand-600 hover:underline">
              Explore
            </Link>
          </div>
          {!summary || summary.recent_changes.length === 0 ? (
            <p className="mt-4 text-xs text-slate-500">
              Multi-report parameter changes will appear here once 2+ dated measurements exist.
            </p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {summary.recent_changes.map((s) => (
                <li key={s.parameter_key} className="flex items-center justify-between py-2.5">
                  <div>
                    <div className="font-semibold text-slate-800">{s.label}</div>
                    <div className="text-slate-500">
                      {s.delta?.latest_value} {s.unit} ({s.delta?.latest_date})
                    </div>
                  </div>
                  {s.delta && (
                    <span className="inline-flex items-center gap-1 font-semibold text-brand-700">
                      {s.delta.direction === "increased" ? (
                        <TrendingUp className="h-3.5 w-3.5" />
                      ) : (
                        <TrendingDown className="h-3.5 w-3.5" />
                      )}
                      {s.delta.absolute_change > 0 ? "+" : ""}
                      {s.delta.absolute_change}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Recent Reports & Abnormal Values */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-slate-900">Recent Medical Reports</h3>
            <Link to="/documents" className="text-xs font-semibold text-brand-600 hover:underline">
              View all
            </Link>
          </div>
          {!summary || summary.recent_reports.length === 0 ? (
            <p className="mt-4 text-sm text-slate-500">No documents uploaded yet.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-sm">
              {summary.recent_reports.map((doc) => (
                <li key={doc.id} className="flex items-center justify-between py-2.5">
                  <div>
                    <Link
                      to={`/documents/${doc.id}`}
                      className="font-medium text-slate-900 hover:text-brand-600"
                    >
                      {doc.title}
                    </Link>
                    <div className="text-xs text-slate-500">
                      {doc.category.replace(/_/g, " ")} · {doc.page_count} page(s) · {doc.processing_status}
                    </div>
                  </div>
                  <span className="text-xs text-slate-500">
                    {doc.document_date || "Undated"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-slate-900">
              Abnormal Values Flagged by Reports
            </h3>
            <Link to="/extracted" className="text-xs font-semibold text-brand-600 hover:underline">
              Inspect All
            </Link>
          </div>
          {!summary || summary.abnormal_values.length === 0 ? (
            <p className="mt-4 text-sm text-slate-500">
              No abnormal flags reported in extracted records.
            </p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {summary.abnormal_values.map((ab) => (
                <li key={ab.record_id} className="flex items-center justify-between py-2.5">
                  <div>
                    <div className="font-semibold text-slate-900">
                      {ab.parameter_name}{" "}
                      <span className="ml-1 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-800">
                        {ab.abnormal_flag}
                      </span>
                    </div>
                    <Link
                      to={`/documents/${ab.document_id}?page=${ab.page_number}`}
                      className="inline-flex items-center gap-1 text-brand-600 hover:underline"
                    >
                      {ab.document_title} (p. {ab.page_number})
                      <ExternalLink className="h-3 w-3" />
                    </Link>
                  </div>
                  <div className="text-right">
                    <div className="font-semibold text-slate-900">{ab.value_display}</div>
                    {ab.ref_range && (
                      <div className="text-slate-500">Ref: {ab.ref_range}</div>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Live Backend & Database Health Card */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Database className="h-5 w-5 text-brand-600" />
            <h3 className="text-base font-semibold text-slate-900">
              System &amp; Infrastructure Health
            </h3>
          </div>
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
            <strong>Error:</strong> {error}
          </div>
        )}

        {health && (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
                  health.status === "healthy"
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-800"
                }`}
              >
                {health.status === "healthy" ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <AlertTriangle className="h-3.5 w-3.5" />
                )}
                Overall: {health.status.toUpperCase()}
              </span>
              <span className="text-slate-500">
                Environment: <strong>{health.environment}</strong>
              </span>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {Object.entries(health.services).map(([name, info]) => {
                const ok = info.status === "up" || info.status === "configured";
                return (
                  <div
                    key={name}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                        {name.replace("_", " ")}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 text-xs font-medium ${
                          ok
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {info.status}
                      </span>
                    </div>
                    {info.detail && (
                      <p className="mt-2 truncate text-xs text-slate-500" title={info.detail}>
                        {info.detail}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
