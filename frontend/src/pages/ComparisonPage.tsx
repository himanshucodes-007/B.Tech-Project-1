import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, ExternalLink, Info, Loader2 } from "lucide-react";
import { fetchComparisonMatrix, type ComparisonMatrix } from "../api/analytics";
import { useToast } from "../context/ToastContext";

const BAR_COLORS = ["#2563eb", "#0ea5e9", "#10b981", "#f59e0b", "#8b5cf6"];

export function ComparisonPage() {
  const { showToast } = useToast();
  const [matrix, setMatrix] = useState<ComparisonMatrix | null>(null);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [includePending, setIncludePending] = useState(false);
  const [selectedParamKeys, setSelectedParamKeys] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  const loadMatrix = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchComparisonMatrix({
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        include_pending: includePending,
      });
      setMatrix(data);
      if (data.rows.length > 0) {
        setSelectedParamKeys((prev) =>
          prev.length > 0
            ? prev.filter((k) => data.rows.some((r) => r.parameter_key === k))
            : data.rows.slice(0, 3).map((r) => r.parameter_key)
        );
      }
    } catch {
      showToast("Failed to load report comparison matrix.", "error");
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, includePending, showToast]);

  useEffect(() => {
    void loadMatrix();
  }, [loadMatrix]);

  const toggleParam = (key: string) => {
    setSelectedParamKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  // Build Recharts grouped bar chart data: one bar group per chronological report column
  const barChartRows =
    matrix?.columns.map((col) => {
      const entry: Record<string, string | number> = {
        date: col.report_date,
        doc: col.document_title,
      };
      matrix.rows
        .filter((r) => selectedParamKeys.includes(r.parameter_key))
        .forEach((row) => {
          const cell = row.cells.find((c) => c.column_key === col.column_key);
          if (cell && !cell.missing && cell.value !== null) {
            entry[row.label] = cell.value;
          }
        });
      return entry;
    }) || [];

  const activeBarSeries =
    matrix?.rows.filter((r) => selectedParamKeys.includes(r.parameter_key)) || [];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Historical Report Comparison</h2>
        <p className="mt-1 text-sm text-slate-600">
          Side-by-side chronological matrix calculated deterministically from validated database records using Pandas.
        </p>
      </div>

      {/* Filters */}
      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-3">
        <div>
          <label className="block text-xs font-medium text-slate-600">From Date</label>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600">To Date</label>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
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
          Building report comparison matrix...
        </div>
      ) : !matrix || matrix.rows.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-12 text-center text-sm text-slate-500">
          No dated lab measurements available for comparison yet.
        </div>
      ) : (
        <>
          <div className="flex items-start gap-2 rounded-xl border border-blue-200 bg-blue-50/70 p-4 text-xs text-slate-700">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />
            <span>{matrix.clinical_disclaimer}</span>
          </div>

          {/* Comparison Matrix Table */}
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Parameter</th>
                    {matrix.columns.map((col) => (
                      <th key={col.column_key} className="px-4 py-3">
                        <div>{col.report_date}</div>
                        <Link
                          to={`/documents/${col.document_id}`}
                          className="font-normal normal-case text-brand-600 hover:underline"
                        >
                          {col.document_title}
                        </Link>
                      </th>
                    ))}
                    <th className="px-4 py-3">Latest vs Prev</th>
                    <th className="px-4 py-3">Net Change</th>
                    <th className="px-4 py-3">Assessment Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {matrix.rows.map((row) => (
                    <tr key={row.parameter_key} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">{row.label}</div>
                        <div className="text-xs text-slate-500">{row.unit || "—"}</div>
                      </td>
                      {row.cells.map((cell) => (
                        <td key={cell.column_key} className="px-4 py-3">
                          {cell.missing ? (
                            <span className="text-xs italic text-slate-400">Missing</span>
                          ) : (
                            <div>
                              <Link
                                to={`/documents/${cell.document_id}?page=${cell.page_number}`}
                                className="inline-flex items-center gap-1 font-semibold text-slate-900 hover:text-brand-600"
                              >
                                {cell.value}
                                <ExternalLink className="h-3 w-3 text-slate-400" />
                              </Link>
                              <div className="flex flex-wrap gap-1 mt-0.5">
                                {cell.abnormal_flag && (
                                  <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-800">
                                    {cell.abnormal_flag}
                                  </span>
                                )}
                                {cell.converted && (
                                  <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] text-indigo-700">
                                    from {cell.value_raw} {cell.unit_raw}
                                  </span>
                                )}
                              </div>
                            </div>
                          )}
                        </td>
                      ))}
                      <td className="px-4 py-3 text-xs font-semibold">
                        {row.latest_vs_previous_abs !== null ? (
                          <span
                            className={
                              row.latest_vs_previous_abs > 0
                                ? "text-brand-700"
                                : row.latest_vs_previous_abs < 0
                                ? "text-amber-700"
                                : "text-slate-600"
                            }
                          >
                            {row.latest_vs_previous_abs > 0 ? "+" : ""}
                            {row.latest_vs_previous_abs} {row.unit}
                            {row.latest_vs_previous_pct !== null && (
                              <div className="font-normal text-slate-500">
                                ({row.latest_vs_previous_pct > 0 ? "+" : ""}
                                {row.latest_vs_previous_pct}%)
                              </div>
                            )}
                          </span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        {row.latest_vs_earliest_abs !== null ? (
                          <>
                            {row.latest_vs_earliest_abs > 0 ? "+" : ""}
                            {row.latest_vs_earliest_abs} {row.unit}
                            {row.latest_vs_earliest_pct !== null &&
                              ` (${row.latest_vs_earliest_pct > 0 ? "+" : ""}${row.latest_vs_earliest_pct}%)`}
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="max-w-xs px-4 py-3 text-xs text-slate-600">
                        {row.change_note}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Recharts Grouped Comparison Bar Chart */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="text-base font-semibold text-slate-900">
                Visual Report Comparison
              </h3>
              <div className="flex flex-wrap gap-2">
                {matrix.rows.map((r) => {
                  const active = selectedParamKeys.includes(r.parameter_key);
                  return (
                    <button
                      key={r.parameter_key}
                      type="button"
                      onClick={() => toggleParam(r.parameter_key)}
                      className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                        active
                          ? "bg-brand-600 text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                      }`}
                    >
                      {r.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {activeBarSeries.length > 0 && (
              <div className="mt-4 h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={barChartRows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Legend />
                    {activeBarSeries.map((s, idx) => (
                      <Bar
                        key={s.parameter_key}
                        dataKey={s.label}
                        fill={BAR_COLORS[idx % BAR_COLORS.length]}
                        radius={[4, 4, 0, 0]}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {matrix.excluded.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-4 w-4" />
                Excluded Incompatible / Incomplete Measurements
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {matrix.excluded.map((ex, idx) => (
                  <li key={idx}>
                    {ex.parameter_label}: {ex.reason} ({ex.count})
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
