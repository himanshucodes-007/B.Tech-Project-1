from dataclasses import dataclass, field
from datetime import date
import re
import uuid
from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.clinical import ExtractedMedicalRecord, HealthParameter
from app.db.seed_parameters import seed_health_parameters
from app.services.analytics.comparison import build_comparison_matrix, build_trend_series
from app.services.rag.retriever import RetrievedChunk, hybrid_retrieve_chunks
from app.services.validation.units import normalize_parameter_name

_MONTH_NUMS: dict[str, int] = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_COMPARE_RE = re.compile(
    r"\b(compare|comparison|change|changed|difference|between|delta|trend|over time|progress|from .+ to)\b",
    re.IGNORECASE,
)
_SUMMARY_RE = re.compile(
    r"\b(summarize|summary|overview|medical history|full history|overall health)\b",
    re.IGNORECASE,
)
_MED_RE = re.compile(r"\b(medicat|medicin|meds\b|drugs?\b|prescri|taking\b|pills?\b|dosage|dose\b)", re.IGNORECASE)
_ALLERGY_RE = re.compile(r"\b(allerg|anaphylax|intoleran)", re.IGNORECASE)
_COND_RE = re.compile(r"\b(diagnos|condition|problem list|illness)", re.IGNORECASE)
_PROC_RE = re.compile(r"\b(surger|operation|procedure|biops)", re.IGNORECASE)
_EXPLANATORY_RE = re.compile(
    r"\b(why|explain|what does|meaning|mean\b|reason|how come|caused|side effect)\b",
    re.IGNORECASE,
)


@dataclass
class RouteDecision:
    route: str  # structured_lookup | analytical_comparison | hybrid_summary | semantic_rag
    parameter_id: str | None = None
    parameter_name: str | None = None
    record_type: str | None = None
    months_mentioned: list[int] = field(default_factory=list)
    year_mentioned: int | None = None
    is_compound: bool = False


def match_parameter_in_question(question: str, parameters: list[HealthParameter]) -> HealthParameter | None:
    q_norm = f" {normalize_parameter_name(question)} "
    best: HealthParameter | None = None
    best_len = 0
    for p in parameters:
        candidates = [p.canonical_name, *(p.aliases or [])]
        for cand in candidates:
            cn = normalize_parameter_name(cand)
            if len(cn) >= 2 and f" {cn} " in q_norm and len(cn) > best_len:
                best = p
                best_len = len(cn)
    return best


def extract_months_and_year(question: str) -> tuple[list[int], int | None]:
    q_low = question.lower()
    months: list[int] = []
    for name, num in _MONTH_NUMS.items():
        if re.search(rf"\b{name}\b", q_low) and num not in months:
            months.append(num)
    m_year = re.search(r"\b(20\d{2}|19\d{2})\b", q_low)
    year = int(m_year.group(1)) if m_year else None
    return months, year


def classify_query_route(question: str, parameters: list[HealthParameter]) -> RouteDecision:
    """Deterministically route the user question across SQL, Pandas, Hybrid, or RAG."""
    q = question.strip()
    matched_param = match_parameter_in_question(q, parameters)
    months, year = extract_months_and_year(q)
    is_compound = bool(_EXPLANATORY_RE.search(q))

    if _SUMMARY_RE.search(q):
        return RouteDecision(
            route="hybrid_summary",
            months_mentioned=months,
            year_mentioned=year,
            is_compound=True,
        )

    # Analytical comparison / delta calculation (Pandas)
    if _COMPARE_RE.search(q) and (matched_param is not None or len(months) >= 2 or "report" in q.lower()):
        return RouteDecision(
            route="analytical_comparison",
            parameter_id=matched_param.id if matched_param else None,
            parameter_name=matched_param.canonical_name if matched_param else None,
            months_mentioned=months,
            year_mentioned=year,
            is_compound=is_compound,
        )

    # Structured SQL lookup for a specific lab parameter
    if matched_param is not None and not _EXPLANATORY_RE.search(q):
        return RouteDecision(
            route="structured_lookup",
            parameter_id=matched_param.id,
            parameter_name=matched_param.canonical_name,
            record_type="lab_result",
            months_mentioned=months,
            year_mentioned=year,
            is_compound=is_compound,
        )

    # Structured SQL lookup for medications / allergies / conditions / procedures
    if _ALLERGY_RE.search(q):
        return RouteDecision(route="structured_lookup", record_type="allergy", is_compound=is_compound)
    if _MED_RE.search(q):
        return RouteDecision(route="structured_lookup", record_type="medication", is_compound=is_compound)
    if _PROC_RE.search(q):
        return RouteDecision(route="structured_lookup", record_type="procedure", is_compound=is_compound)
    if _COND_RE.search(q):
        return RouteDecision(route="structured_lookup", record_type="condition", is_compound=is_compound)

    return RouteDecision(
        route="semantic_rag",
        parameter_id=matched_param.id if matched_param else None,
        parameter_name=matched_param.canonical_name if matched_param else None,
        months_mentioned=months,
        year_mentioned=year,
    )


def _filter_by_months_year(
    records: list[ExtractedMedicalRecord],
    months: list[int],
    year: int | None,
) -> list[ExtractedMedicalRecord]:
    out = []
    for r in records:
        dt: date | None = r.report_date or (r.document.document_date if r.document else None)
        if months and (dt is None or dt.month not in months):
            continue
        if year and (dt is None or dt.year != year):
            continue
        out.append(r)
    return out


def execute_structured_lookup(
    db: Session,
    *,
    user_id: uuid.UUID,
    decision: RouteDecision,
) -> dict | None:
    """
    Execute direct PostgreSQL structured lookup with zero LLM involvement.
    Returns None if no records match so the caller can fall back to semantic RAG.
    """
    stmt = (
        select(ExtractedMedicalRecord)
        .options(selectinload(ExtractedMedicalRecord.document))
        .where(
            and_(
                ExtractedMedicalRecord.user_id == user_id,
                ExtractedMedicalRecord.verification_status != "rejected",
            )
        )
    )
    if decision.parameter_id:
        stmt = stmt.where(ExtractedMedicalRecord.parameter_id == decision.parameter_id)
    elif decision.record_type:
        stmt = stmt.where(ExtractedMedicalRecord.record_type == decision.record_type)

    rows = list(
        db.scalars(
            stmt.order_by(desc(ExtractedMedicalRecord.report_date), desc(ExtractedMedicalRecord.created_at))
        ).all()
    )

    if decision.months_mentioned or decision.year_mentioned:
        filtered = _filter_by_months_year(rows, decision.months_mentioned, decision.year_mentioned)
        if filtered:
            rows = filtered
        elif decision.months_mentioned:
            # Explicit month requested with zero matching rows
            return None

    if not rows:
        return None

    structured_rows = []
    citations = []
    for r in rows[:10]:
        eff_date = r.report_date or (r.document.document_date if r.document else None)
        val_str = (
            f"{r.comparator or ''}{r.value_numeric} {r.unit_raw or ''}".strip()
            if r.value_numeric is not None
            else (r.value_text or "Recorded")
        )
        doc_title = r.document.title if r.document else "Document"
        doc_file = r.document.original_filename if r.document else None
        structured_rows.append(
            {
                "parameter": decision.parameter_name or r.parameter_name_raw,
                "value": val_str,
                "date": eff_date.isoformat() if eff_date else "Undated",
                "status": r.verification_status,
                "abnormal_flag": r.abnormal_flag,
                "document_id": str(r.document_id),
                "document_title": doc_title,
                "page_number": r.page_number,
            }
        )
        citations.append(
            {
                "document_id": r.document_id,
                "document_title": doc_title,
                "original_filename": doc_file,
                "page_number": r.page_number,
                "chunk_id": None,
                "quote_excerpt": r.source_quote,
                "relevance_score": 1.0,
            }
        )

    if decision.parameter_id:
        latest = structured_rows[0]
        summary_lines = [
            f"From your structured medical records for {decision.parameter_name}:",
            f"Latest recorded value: {latest['value']} on {latest['date']} "
            f"(Source: {latest['document_title']}, Page {latest['page_number']}, status: {latest['status']}) [1].",
        ]
        if len(structured_rows) > 1:
            summary_lines.append(
                f"Total matching measurements found: {len(structured_rows)} (see table below)."
            )
    else:
        cat_label = (decision.record_type or "record").replace("_", " ")
        summary_lines = [
            f"Found {len(structured_rows)} {cat_label} entries in your extracted records:"
        ]
        for idx, sr in enumerate(structured_rows[:6], start=1):
            summary_lines.append(
                f"- {sr['parameter']}: {sr['value']} ({sr['date']}, {sr['document_title']} p.{sr['page_number']}) [{idx}]"
            )

    return {
        "answer": "\n".join(summary_lines),
        "structured_rows": structured_rows,
        "citations": citations,
    }


def execute_analytical_comparison(
    db: Session,
    *,
    user_id: uuid.UUID,
    decision: RouteDecision,
) -> dict | None:
    """
    Execute deterministic Pandas comparison across chronological reports.
    """
    seed_health_parameters(db)
    params = db.scalars(select(HealthParameter)).all()
    params_by_id = {p.id: p for p in params}

    records = list(
        db.scalars(
            select(ExtractedMedicalRecord)
            .options(selectinload(ExtractedMedicalRecord.document))
            .where(
                and_(
                    ExtractedMedicalRecord.user_id == user_id,
                    ExtractedMedicalRecord.record_type == "lab_result",
                    ExtractedMedicalRecord.verification_status.in_(["verified", "pending_review"]),
                )
            )
        ).all()
    )
    if decision.parameter_id:
        records = [r for r in records if r.parameter_id == decision.parameter_id]
    if decision.months_mentioned or decision.year_mentioned:
        month_filtered = _filter_by_months_year(
            records, decision.months_mentioned, decision.year_mentioned
        )
        if month_filtered:
            records = month_filtered

    if not records:
        return None

    matrix = build_comparison_matrix(records, params_by_id)
    if not matrix["rows"]:
        return None

    lines: list[str] = [
        f"Deterministic Pandas comparison across {len(matrix['columns'])} dated report(s):"
    ]
    comparison_rows = []
    citations = []
    seen_cite: set[tuple[str, int]] = set()

    for row in matrix["rows"][:8]:
        present = [c for c in row["cells"] if not c["missing"]]
        pts_text = ", ".join(
            f"{c['value']} {c['unit']} ({col['report_date']})"
            for c, col in zip(row["cells"], matrix["columns"])
            if not c["missing"]
        )
        delta_txt = ""
        if row["latest_vs_previous_abs"] is not None:
            sign = "+" if row["latest_vs_previous_abs"] > 0 else ""
            pct = (
                f" ({sign}{row['latest_vs_previous_pct']}%)"
                if row["latest_vs_previous_pct"] is not None
                else ""
            )
            delta_txt = f" — Change: {sign}{row['latest_vs_previous_abs']} {row['unit']}{pct}"
        lines.append(f"- {row['label']}: {pts_text}{delta_txt}")

        comparison_rows.append(
            {
                "parameter": row["label"],
                "unit": row["unit"],
                "measurements": [
                    {
                        "date": col["report_date"].isoformat(),
                        "document_id": str(col["document_id"]),
                        "document_title": col["document_title"],
                        "value": c["value"] if not c["missing"] else None,
                        "missing": c["missing"],
                        "page_number": c.get("page_number"),
                    }
                    for c, col in zip(row["cells"], matrix["columns"])
                ],
                "abs_change": row["latest_vs_previous_abs"],
                "pct_change": row["latest_vs_previous_pct"],
                "net_abs_change": row["latest_vs_earliest_abs"],
                "net_pct_change": row["latest_vs_earliest_pct"],
                "change_note": row["change_note"],
            }
        )

        for c, col in zip(row["cells"], matrix["columns"]):
            if c["missing"] or not c.get("document_id"):
                continue
            key = (str(c["document_id"]), int(c["page_number"] or 1))
            if key not in seen_cite:
                seen_cite.add(key)
                citations.append(
                    {
                        "document_id": c["document_id"],
                        "document_title": col["document_title"],
                        "original_filename": None,
                        "page_number": int(c["page_number"] or 1),
                        "chunk_id": None,
                        "quote_excerpt": str(c.get("source_quote") or f"{row['label']}: {c['value']} {c['unit']}"),
                        "relevance_score": 1.0,
                    }
                )

    lines.append("")
    lines.append(matrix["clinical_disclaimer"])

    return {
        "answer": "\n".join(lines),
        "comparison_rows": comparison_rows,
        "citations": citations,
    }


def gather_hybrid_summary_context(
    db: Session,
    *,
    user_id: uuid.UUID,
    question: str,
) -> tuple[str, list[RetrievedChunk]]:
    """Combine structured DB summary facts with semantic RAG chunks for hybrid_summary."""
    records = list(
        db.scalars(
            select(ExtractedMedicalRecord)
            .options(selectinload(ExtractedMedicalRecord.document))
            .where(
                and_(
                    ExtractedMedicalRecord.user_id == user_id,
                    ExtractedMedicalRecord.verification_status != "rejected",
                )
            )
            .order_by(desc(ExtractedMedicalRecord.report_date), desc(ExtractedMedicalRecord.created_at))
            .limit(20)
        ).all()
    )
    structured_summary = "\n".join(
        f"- [{r.record_type}] {r.parameter_name_raw}: "
        f"{r.value_numeric if r.value_numeric is not None else r.value_text} {r.unit_raw or ''} "
        f"(Date: {r.report_date or 'undated'}, {r.document.title if r.document else 'Doc'} p.{r.page_number}, status: {r.verification_status})"
        for r in records
    )
    chunks = hybrid_retrieve_chunks(db, user_id=user_id, query=question, top_k=6)
    return structured_summary, chunks
