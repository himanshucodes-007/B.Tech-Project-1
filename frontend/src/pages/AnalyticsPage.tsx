import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  ExternalLink,
  Info,
  Loader2,
  TrendingDown,
  TrendingUp,
  Minus,
} from "lucide-react";
import { fetchTrends, type TrendSeries } from "../api/analytics";
import { useToast } from "../context/ToastContext";

export function AnalyticsPage() {
  const { showToast } = useToast();
  const [seriesList, setSeriesList] = useState<TrendSeries[]>([]);
  const [selectedKey, setSelectedKey] = useState<string>("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [includePending, setIncludePending] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadTrends = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchTrends({
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        include_pending: includePending,
        min_points: 1,
      });
      setSeriesList(data);
      if (data.length > 0) {
        setSelectedKey((prev) =>
          prev && data.some((s) => s.parameter_key === prev) ? prev : data[0].parameter_key
        );
      } else {
        setSelectedKey("");
      }
    } catch {
      showToast("Failed to load historical analytics.", "error");
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, includePending, showToast]);

  useEffect(() => {
    void loadTrends();
  }, [loadTrends]);

  const activeSeries = seriesList.find((s) => s.parameter_key === selectedKey) || null;

  const chartData =
    activeSeries?.points.map((pt) => ({
      date: pt.date,
      value: pt.value,
      label: `${pt.date} (p.${pt.page_number})`,
      document_title: pt.document_title,
      unit: pt.unit,
      flag: pt.abnormal_flag,
    })) || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Historical Health Analytics</h2>
          <p className="mt-1 text-sm text-slate-600">
            Track longitudinal parameters with deterministic unit conversion and clickable source citations.
          </p>
        </div>
        <Link
          to="/compare"
          className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        >
          Open Multi-Report Comparison
        </Link>
      </div>

      {/* Filters */}
      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-4">
        <div>
          <label className="block text-xs font-medium text-slate-600">Health Parameter</label>
          <select
            value={selectedKey}
            onChange={(e) => setSelectedKey(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
          >
            {seriesList.length === 0 ? (
              <option value="">No trendable parameters</option>
            ) : (
              seriesList.map((s) => (
                <option key={s.parameter_key} value={s.parameter_key}>
                  {s.label} ({s.points.length})
                </option>
              ))
            )}
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-600">From Date</label>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-600">To Date</label>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
          />
        </div>

        <div className="flex items-end pb-2">
          <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includePending}
              onChange={(e) => setIncludePending(e.target.checked)}
              className="rounded border-slate-300 text-brand-600"
            />
            Include pending review items
          </label>
        </div>
      </div>

      {loading ? (
        <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-16 text-sm text-slate-500">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-brand-600" />
          Computing longitudinal trends...
        </div>
      ) : !activeSeries ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <p className="text-sm font-medium text-slate-700">
            No validated numeric lab parameters found for the selected filters.
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Extract and verify lab reports first, or toggle &ldquo;Include pending review items&rdquo; to preview unverified extractions.
          </p>
        </div>
      ) : (
        <>
          {/* Delta & Clinical Interpretation Card */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {activeSeries.category} · Canonical Unit: {activeSeries.unit || "—"}
                </div>
                <h3 className="mt-0.5 text-xl font-bold text-slate-900">{activeSeries.label}</h3>
              </div>

              {activeSeries.delta && (
                <div className="flex items-center gap-3 rounded-lg bg-slate-50 px-4 py-2.5">
                  {activeSeries.delta.direction === "increased" ? (
                    <TrendingUp className="h-5 w-5 text-brand-600" />
                  ) : activeSeries.delta.direction === "decreased" ? (
                    <TrendingDown className="h-5 w-5 text-brand-600" />
                  ) : (
                    <Minus className="h-5 w-5 text-slate-500" />
                  )}
                  <div className="text-xs">
                    <div className="font-semibold text-slate-900">
                      {activeSeries.delta.absolute_change > 0 ? "+" : ""}
                      {activeSeries.delta.absolute_change} {activeSeries.unit}
                      {activeSeries.delta.percentage_change !== null
                        ? ` (${activeSeries.delta.percentage_change > 0 ? "+" : ""}${activeSeries.delta.percentage_change}%)`
                        : ""}
                    </div>
                    <div className="text-slate-500">
                      {activeSeries.delta.previous_date} → {activeSeries.delta.latest_date}
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="mt-3 flex items-start gap-2 rounded-lg bg-blue-50/70 p-3 text-xs text-slate-700">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />
              <span>{activeSeries.interpretation_note}</span>
            </div>
          </div>

          {/* Recharts Line & Bar Visualizations */}
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h4 className="text-sm font-semibold text-slate-900">
                Chronological Trend ({activeSeries.unit})
              </h4>
              <div className="mt-4 h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 10, right: 20, bottom: 5, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} domain={["auto", "auto"]} />
                    <Tooltip
                      formatter={(val: number) => [`${val} ${activeSeries.unit}`, activeSeries.label]}
                    />
                    {activeSeries.ref_low !== null && (
                      <ReferenceLine
                        y={activeSeries.ref_low}
                        stroke="#10b981"
                        strokeDasharray="4 4"
                        label={{ value: `Low (${activeSeries.ref_low})`, fontSize: 10, fill: "#059669" }}
                      />
                    )}
                    {activeSeries.ref_high !== null && (
                      <ReferenceLine
                        y={activeSeries.ref_high}
                        stroke="#f59e0b"
                        strokeDasharray="4 4"
                        label={{ value: `High (${activeSeries.ref_high})`, fontSize: 10, fill: "#d97706" }}
                      />
                    )}
                    <Line
                      type="monotone"
                      dataKey="value"
                      stroke="#2563eb"
                      strokeWidth={2.5}
                      dot={{ r: 5, fill: "#2563eb" }}
                      activeDot={{ r: 7 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h4 className="text-sm font-semibold text-slate-900">
                Report-by-Report Value Comparison ({activeSeries.unit})
              </h4>
              <div className="mt-4 h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 10, right: 20, bottom: 5, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} />
                    <Tooltip
                      formatter={(val: number) => [`${val} ${activeSeries.unit}`, activeSeries.label]}
                    />
                    <Bar dataKey="value" fill="#3b82f6" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Measurement Provenance Table */}
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <div className="border-b border-slate-100 px-5 py-3.5">
              <h4 className="text-sm font-semibold text-slate-900">
                Source Measurements &amp; Traceability
              </h4>
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Normalized Value</th>
                    <th className="px-4 py-3">As Printed</th>
                    <th className="px-4 py-3">Flag / Status</th>
                    <th className="px-4 py-3">Source Document &amp; Page</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {activeSeries.points.map((pt) => (
                    <tr key={pt.record_id}>
                      <td className="px-4 py-3 font-medium text-slate-800">{pt.date}</td>
                      <td className="px-4 py-3 font-semibold text-slate-900">
                        {pt.value} {pt.unit}
                        {pt.converted && (
                          <span className="ml-2 rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] font-medium text-indigo-700">
                            Converted
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {pt.value_raw} {pt.unit_raw || ""}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {pt.abnormal_flag && (
                          <span className="mr-1.5 rounded bg-rose-100 px-1.5 py-0.5 font-semibold text-rose-800">
                            {pt.abnormal_flag}
                          </span>
                        )}
                        <span className="text-slate-600">{pt.verification_status}</span>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <Link
                          to={`/documents/${pt.document_id}?page=${pt.page_number}`}
                          className="inline-flex items-center gap-1 font-medium text-brand-600 hover:underline"
                        >
                          {pt.document_title} (Page {pt.page_number})
                          <ExternalLink className="h-3 w-3" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {activeSeries.excluded.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-4 w-4" />
                Excluded Measurements (Safety Guard)
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {activeSeries.excluded.map((ex, i) => (
                  <li key={i}>
                    {ex.parameter_label}: {ex.reason} ({ex.count} record(s))
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}
