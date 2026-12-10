import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Bot,
  Calculator,
  CheckCircle2,
  Database,
  ExternalLink,
  FileText,
  Info,
  Layers,
  Loader2,
  MessageSquarePlus,
  Search,
  Send,
  ShieldAlert,
  Trash2,
  User as UserIcon,
} from "lucide-react";
import {
  askAssistant,
  createChatSession,
  deleteChatSession,
  getChatSession,
  listChatSessions,
  type ChatMessage,
  type ChatSession,
  type SourceCitation,
} from "../api/chat";
import { useToast } from "../context/ToastContext";

const SAMPLE_QUESTIONS = [
  "What was my hemoglobin level in my latest blood report?",
  "Compare my blood reports from January and June.",
  "What medications are mentioned in my uploaded prescriptions?",
  "Which reports contain information about Vitamin D or glucose?",
  "Summarize my medical history from the uploaded documents.",
];

function RouteBadge({ route }: { route: string | null }) {
  if (!route) return null;
  if (route === "structured_lookup") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
        <Database className="h-3 w-3" /> SQL Lookup
      </span>
    );
  }
  if (route === "analytical_comparison") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-cyan-50 px-2 py-0.5 text-[11px] font-semibold text-cyan-800">
        <Calculator className="h-3 w-3" /> Pandas Comparison
      </span>
    );
  }
  if (route === "hybrid_summary" || route === "hybrid_compound") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-semibold text-violet-700">
        <Layers className="h-3 w-3" /> Hybrid (SQL + RAG)
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
      <Search className="h-3 w-3" /> Semantic RAG
    </span>
  );
}

function VerificationBadge({ status }: { status: string | null }) {
  if (status === "verified_grounded" || status === "verified_sql" || status === "verified_pandas") {
    const label =
      status === "verified_sql"
        ? "Verified DB Record"
        : status === "verified_pandas"
        ? "Verified Python Math"
        : "Verified Grounding";
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
        <CheckCircle2 className="h-3 w-3" /> {label}
      </span>
    );
  }
  if (status === "unverified_withheld") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700">
        <AlertTriangle className="h-3 w-3" /> Unverified Claim Withheld
      </span>
    );
  }
  if (status === "no_context") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        <Info className="h-3 w-3" /> No Supporting Records
      </span>
    );
  }
  if (status === "degraded_excerpts") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
        <Info className="h-3 w-3" /> Excerpt Mode
      </span>
    );
  }
  return null;
}

function renderWithInlineCitations(
  text: string,
  citations: SourceCitation[],
  onFocusCitation: (msgKey: string, idx: number) => void,
  msgId: string
): ReactNode[] {
  const parts = text.split(/(\[\d{1,2}\])/g);
  return parts.map((part, i) => {
    const match = part.match(/^\[(\d{1,2})\]$/);
    if (!match) return <span key={i}>{part}</span>;
    const idx = Number(match[1]);
    const cit = citations[idx - 1];
    if (!cit) return <span key={i}>{part}</span>;
    return (
      <button
        key={i}
        type="button"
        onClick={() => onFocusCitation(msgId, idx)}
        title={`${cit.original_filename || cit.document_title} · Page ${cit.page_number}`}
        className="mx-0.5 inline-flex items-center rounded bg-brand-100 px-1.5 py-0.2 text-xs font-bold text-brand-700 hover:bg-brand-200"
      >
        [{idx}]
      </button>
    );
  });
}

interface StructuredRowPayload {
  parameter: string;
  value: string;
  date: string;
  status: string;
  abnormal_flag?: string | null;
  document_id: string;
  document_title: string;
  page_number: number;
}

interface ComparisonRowPayload {
  parameter: string;
  unit: string;
  measurements: {
    date: string;
    document_id: string;
    document_title: string;
    value: number | null;
    missing: boolean;
    page_number: number | null;
  }[];
  abs_change: number | null;
  pct_change: number | null;
}

export function AssistantPage() {
  const { showToast } = useToast();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [sending, setSending] = useState(false);
  const [highlightedCit, setHighlightedCit] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadSessions = useCallback(async () => {
    setLoadingSessions(true);
    try {
      const list = await listChatSessions();
      setSessions(list);
      if (list.length > 0) {
        setActiveId((prev) => (prev && list.some((s) => s.id === prev) ? prev : list[0].id));
      } else {
        setActiveId(null);
        setMessages([]);
      }
    } catch {
      showToast("Failed to load chat sessions.", "error");
    } finally {
      setLoadingSessions(false);
    }
  }, [showToast]);

  useEffect(() => {
    void loadSessions();
  }, [loadSessions]);

  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    getChatSession(activeId)
      .then((detail) => setMessages(detail.messages))
      .catch(() => showToast("Failed to load conversation messages.", "error"));
  }, [activeId, showToast]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const handleFocusCitation = (msgId: string, idx: number) => {
    const key = `${msgId}-${idx}`;
    setHighlightedCit(key);
    const el = document.getElementById(`cit-${key}`);
    el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  const handleNewChat = async () => {
    try {
      const created = await createChatSession();
      setSessions((prev) => [created, ...prev]);
      setActiveId(created.id);
      setMessages([]);
    } catch {
      showToast("Unable to create new chat session.", "error");
    }
  };

  const handleDeleteSession = async (id: string) => {
    try {
      await deleteChatSession(id);
      const remaining = sessions.filter((s) => s.id !== id);
      setSessions(remaining);
      if (activeId === id) {
        setActiveId(remaining[0]?.id || null);
      }
      showToast("Conversation deleted.", "success");
    } catch {
      showToast("Failed to delete conversation.", "error");
    }
  };

  const sendQuestion = async (questionText: string) => {
    const q = questionText.trim();
    if (!q || sending) return;

    setSending(true);
    setInput("");
    try {
      let targetSessionId = activeId;
      if (!targetSessionId) {
        const created = await createChatSession(q.slice(0, 60));
        setSessions((prev) => [created, ...prev]);
        targetSessionId = created.id;
        setActiveId(created.id);
      }

      const optimisticUser: ChatMessage = {
        id: `temp-${Date.now()}`,
        session_id: targetSessionId,
        role: "user",
        content: q,
        route_taken: null,
        verification_status: null,
        analytical_payload: null,
        created_at: new Date().toISOString(),
        citations: [],
      };
      setMessages((prev) => [...prev, optimisticUser]);

      const assistantReply = await askAssistant(targetSessionId, q);
      const refreshed = await getChatSession(targetSessionId);
      setMessages(refreshed.messages);
      setSessions((prev) =>
        prev.map((s) => (s.id === targetSessionId ? { ...s, title: refreshed.title } : s))
      );
      if (assistantReply.verification_status === "degraded_excerpts") {
        showToast("LLM unavailable — showing retrieved source excerpts.", "info");
      } else if (assistantReply.verification_status === "unverified_withheld") {
        showToast("Draft answer withheld due to unverified numeric/citation claims.", "error");
      }
    } catch {
      showToast("Assistant request failed. Verify backend and Qdrant are running.", "error");
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendQuestion(input);
  };

  return (
    <div className="grid h-[calc(100vh-8.5rem)] gap-4 lg:grid-cols-4">
      {/* Sessions Sidebar */}
      <div className="flex flex-col rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
        <button
          type="button"
          onClick={handleNewChat}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brand-600 px-3 py-2 text-xs font-semibold text-white hover:bg-brand-700"
        >
          <MessageSquarePlus className="h-4 w-4" />
          New Consultation
        </button>

        <div className="mt-3 flex-1 space-y-1 overflow-y-auto">
          {loadingSessions ? (
            <div className="py-6 text-center text-xs text-slate-400">Loading chats...</div>
          ) : sessions.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-400">
              Ask a question to start a session.
            </div>
          ) : (
            sessions.map((s) => (
              <div
                key={s.id}
                className={`group flex items-center justify-between rounded-lg px-3 py-2 text-xs transition ${
                  activeId === s.id
                    ? "bg-brand-50 font-semibold text-brand-700"
                    : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                <button
                  type="button"
                  onClick={() => setActiveId(s.id)}
                  className="min-w-0 flex-1 truncate text-left"
                >
                  {s.title}
                </button>
                <button
                  type="button"
                  onClick={() => handleDeleteSession(s.id)}
                  className="ml-2 hidden rounded p-1 text-slate-400 hover:text-rose-600 group-hover:inline-block"
                  title="Delete chat"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Chat Thread */}
      <div className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-3">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <div>
            <h2 className="text-base font-bold text-slate-900">AI Medical Record Assistant</h2>
            <p className="text-xs text-slate-500">
              Hybrid SQL, Pandas Analytical, &amp; Qdrant RAG query routing with page citations
            </p>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-800">
            <ShieldAlert className="h-3.5 w-3.5" />
            Not medical advice
          </span>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {messages.length === 0 ? (
            <div className="mx-auto max-w-xl py-8 text-center">
              <Bot className="mx-auto h-10 w-10 text-brand-600" />
              <h3 className="mt-3 text-base font-semibold text-slate-900">
                Ask about your uploaded medical reports
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Structured lookups query PostgreSQL directly, comparisons calculate deltas in Pandas, and narrative questions use grounded RAG.
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {SAMPLE_QUESTIONS.map((sq) => (
                  <button
                    key={sq}
                    type="button"
                    onClick={() => void sendQuestion(sq)}
                    className="rounded-full border border-slate-200 bg-slate-50 px-3.5 py-1.5 text-xs text-slate-700 hover:border-brand-400 hover:bg-brand-50"
                  >
                    {sq}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) => {
              const payload = (m.analytical_payload || {}) as {
                evidence_coverage?: { weak?: boolean; missing_terms?: string[]; ratio?: number };
                safety_footer?: { allergies?: string[]; medications?: string[]; note?: string };
                structured_rows?: StructuredRowPayload[];
                comparison_rows?: ComparisonRowPayload[];
              };

              return (
                <div
                  key={m.id}
                  className={`flex gap-3 ${m.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {m.role === "assistant" && (
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-50 text-brand-600">
                      <Bot className="h-4 w-4" />
                    </div>
                  )}

                  <div
                    className={`max-w-2xl rounded-2xl px-4 py-3 text-sm ${
                      m.role === "user"
                        ? "bg-brand-600 text-white"
                        : "border border-slate-200 bg-slate-50 text-slate-800"
                    }`}
                  >
                    {m.role === "assistant" && (m.route_taken || m.verification_status) && (
                      <div className="mb-2 flex flex-wrap items-center gap-1.5">
                        <RouteBadge route={m.route_taken} />
                        <VerificationBadge status={m.verification_status} />
                      </div>
                    )}

                    <div className="whitespace-pre-wrap leading-relaxed">
                      {m.role === "assistant"
                        ? renderWithInlineCitations(
                            m.content,
                            m.citations || [],
                            handleFocusCitation,
                            m.id
                          )
                        : m.content}
                    </div>

                    {/* Structured SQL Table */}
                    {m.role === "assistant" &&
                      payload.structured_rows &&
                      payload.structured_rows.length > 0 && (
                        <div className="mt-3 overflow-x-auto rounded-lg border border-slate-200 bg-white">
                          <table className="min-w-full divide-y divide-slate-100 text-xs">
                            <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                              <tr>
                                <th className="px-3 py-2">Parameter</th>
                                <th className="px-3 py-2">Value</th>
                                <th className="px-3 py-2">Date</th>
                                <th className="px-3 py-2">Source</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100">
                              {payload.structured_rows.map((sr, i) => (
                                <tr key={i}>
                                  <td className="px-3 py-2 font-medium text-slate-900">
                                    {sr.parameter}
                                  </td>
                                  <td className="px-3 py-2 font-semibold text-slate-900">
                                    {sr.value}
                                  </td>
                                  <td className="px-3 py-2 text-slate-600">{sr.date}</td>
                                  <td className="px-3 py-2">
                                    <Link
                                      to={`/documents/${sr.document_id}?page=${sr.page_number}`}
                                      className="text-brand-600 hover:underline"
                                    >
                                      {sr.document_title} p.{sr.page_number}
                                    </Link>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}

                    {/* Pandas Comparison Table */}
                    {m.role === "assistant" &&
                      payload.comparison_rows &&
                      payload.comparison_rows.length > 0 && (
                        <div className="mt-3 overflow-x-auto rounded-lg border border-slate-200 bg-white">
                          <table className="min-w-full divide-y divide-slate-100 text-xs">
                            <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                              <tr>
                                <th className="px-3 py-2">Parameter</th>
                                <th className="px-3 py-2">Measurements</th>
                                <th className="px-3 py-2">Delta</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100">
                              {payload.comparison_rows.map((cr, i) => (
                                <tr key={i}>
                                  <td className="px-3 py-2 font-medium text-slate-900">
                                    {cr.parameter} ({cr.unit})
                                  </td>
                                  <td className="px-3 py-2 space-y-0.5">
                                    {cr.measurements.map((pt, j) => (
                                      <div key={j}>
                                        {pt.missing ? (
                                          <span className="italic text-slate-400">
                                            {pt.date}: Missing
                                          </span>
                                        ) : (
                                          <Link
                                            to={`/documents/${pt.document_id}?page=${pt.page_number ?? 1}`}
                                            className="text-slate-800 hover:text-brand-600 hover:underline"
                                          >
                                            {pt.date}: <strong>{pt.value}</strong> (p.
                                            {pt.page_number ?? 1})
                                          </Link>
                                        )}
                                      </div>
                                    ))}
                                  </td>
                                  <td className="px-3 py-2 font-semibold text-brand-700">
                                    {cr.abs_change !== null
                                      ? `${cr.abs_change > 0 ? "+" : ""}${cr.abs_change} ${cr.unit}${
                                          cr.pct_change !== null
                                            ? ` (${cr.pct_change > 0 ? "+" : ""}${cr.pct_change}%)`
                                            : ""
                                        }`
                                      : "—"}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}

                    {m.role === "assistant" && payload.evidence_coverage?.weak && (
                      <div className="mt-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                        <strong>Coverage Notice:</strong> Terms not found in retrieved passages:{" "}
                        {payload.evidence_coverage.missing_terms?.join(", ")}.
                      </div>
                    )}

                    {m.role === "assistant" && m.citations && m.citations.length > 0 && (
                      <div className="mt-3 space-y-2 border-t border-slate-200 pt-2.5">
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                          Sources ({m.citations.length})
                        </div>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {m.citations.map((cit, idx) => {
                            const citKey = `${m.id}-${idx + 1}`;
                            const active = highlightedCit === citKey;
                            const firstLine = cit.quote_excerpt.split("\n")[0] || cit.quote_excerpt;
                            return (
                              <div
                                key={cit.id}
                                id={`cit-${citKey}`}
                                className={`rounded-lg border p-2.5 text-xs transition ${
                                  active
                                    ? "border-brand-500 bg-brand-50/40 ring-2 ring-brand-200"
                                    : "border-slate-200 bg-white"
                                }`}
                              >
                                <Link
                                  to={`/documents/${cit.document_id}?page=${cit.page_number}&quote=${encodeURIComponent(
                                    firstLine.slice(0, 120)
                                  )}`}
                                  className="inline-flex max-w-full items-center gap-1 font-semibold text-brand-600 hover:underline"
                                >
                                  <FileText className="h-3.5 w-3.5 shrink-0" />
                                  <span className="truncate">
                                    [{idx + 1}] {cit.original_filename || cit.document_title} · Page{" "}
                                    {cit.page_number}
                                  </span>
                                  <ExternalLink className="h-3 w-3 shrink-0" />
                                </Link>
                                <p className="mt-1 line-clamp-3 font-mono text-[11px] text-slate-600">
                                  {cit.quote_excerpt}
                                </p>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {m.role === "assistant" && payload.safety_footer && (
                      <div className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] text-slate-600">
                        <div>
                          <strong>Allergies on record:</strong>{" "}
                          {payload.safety_footer.allergies &&
                          payload.safety_footer.allergies.length > 0
                            ? payload.safety_footer.allergies.join(", ")
                            : "None recorded"}
                        </div>
                        <div>
                          <strong>Medications on record:</strong>{" "}
                          {payload.safety_footer.medications &&
                          payload.safety_footer.medications.length > 0
                            ? payload.safety_footer.medications.join(", ")
                            : "None recorded"}
                        </div>
                      </div>
                    )}
                  </div>

                  {m.role === "user" && (
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-200 text-slate-700">
                      <UserIcon className="h-4 w-4" />
                    </div>
                  )}
                </div>
              );
            })
          )}

          {sending && (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-brand-600" />
              Routing query and verifying sources...
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <form onSubmit={handleSubmit} className="border-t border-slate-100 p-3">
          <div className="flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask a question about your uploaded medical records..."
              className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:border-brand-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              Ask
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
