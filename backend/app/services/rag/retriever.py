from dataclasses import dataclass
import re
import uuid
from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.document import MedicalDocument
from app.db.models.rag import DocumentChunk
from app.services.rag.embedder import embed_query
from app.services.rag.qdrant_store import search_user_vectors

_CONCEPT_EXPANSIONS: dict[str, list[str]] = {
    "kidney": ["creatinine", "bun", "egfr", "urea"],
    "renal": ["creatinine", "bun", "egfr"],
    "liver": ["alt", "ast", "alp", "bilirubin", "albumin"],
    "sugar": ["glucose", "hba1c", "fasting"],
    "diabetes": ["glucose", "hba1c"],
    "thyroid": ["tsh", "free t4"],
    "anemia": ["hemoglobin", "hematocrit", "ferritin", "mcv"],
    "cholesterol": ["cholesterol", "hdl", "ldl", "triglycerides"],
    "lipid": ["cholesterol", "hdl", "ldl", "triglycerides"],
}


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    original_filename: str
    page_number: int
    report_date: str | None
    section_label: str | None
    raw_text: str
    rrf_score: float
    dense_score: float | None = None
    keyword_score: float | None = None


def _expand_query_terms(query: str) -> str:
    q_norm = re.sub(r"[^a-z0-9\s]", " ", query.lower())
    padded = f" {q_norm} "
    extras: list[str] = []
    for concept, terms in _CONCEPT_EXPANSIONS.items():
        if f" {concept} " in padded:
            extras.extend(terms)
    words = [w for w in q_norm.split() if len(w) >= 2]
    combined = list(dict.fromkeys([*words, *extras]))
    return " OR ".join(combined[:18]) if combined else query


def hybrid_retrieve_chunks(
    db: Session,
    *,
    user_id: uuid.UUID,
    query: str,
    top_k: int = 6,
    document_id: uuid.UUID | None = None,
) -> list[RetrievedChunk]:
    """
    Hybrid semantic (Qdrant) + keyword (PostgreSQL tsvector) retrieval fused with
    Reciprocal Rank Fusion (RRF). Strictly scoped to `user_id`.
    """
    rrf_k = 60.0
    rrf_scores: dict[uuid.UUID, float] = {}
    dense_scores: dict[uuid.UUID, float] = {}
    kw_scores: dict[uuid.UUID, float] = {}

    # 1. Dense semantic search via Qdrant (filtered by user_id)
    try:
        q_vec = embed_query(query)
        if q_vec:
            v_hits = search_user_vectors(
                user_id=user_id,
                query_vector=q_vec,
                top_k=max(12, top_k * 2),
                document_id=document_id,
            )
            for rank, hit in enumerate(v_hits, start=1):
                try:
                    cid = uuid.UUID(hit.chunk_id)
                except ValueError:
                    continue
                dense_scores[cid] = hit.score
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)
    except Exception:
        # Degrade cleanly to PostgreSQL keyword search if Qdrant/embedder unavailable
        pass

    # 2. Keyword search via PostgreSQL FTS (tsvector)
    ts_expr = _expand_query_terms(query)
    if ts_expr.strip():
        tsq = func.websearch_to_tsquery("english", ts_expr)
        rank_col = func.ts_rank(DocumentChunk.search_vector, tsq)
        stmt = (
            select(DocumentChunk.id, rank_col.label("kw_rank"))
            .where(
                and_(
                    DocumentChunk.user_id == user_id,
                    DocumentChunk.search_vector.op("@@")(tsq),
                )
            )
            .order_by(desc("kw_rank"))
            .limit(max(12, top_k * 2))
        )
        if document_id is not None:
            stmt = stmt.where(DocumentChunk.document_id == document_id)

        kw_rows = db.execute(stmt).all()
        for rank, (cid, kw_score) in enumerate(kw_rows, start=1):
            kw_scores[cid] = float(kw_score or 0.0)
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

    if not rrf_scores:
        return []

    ranked_ids = [
        cid for cid, _ in sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    ]

    # Re-fetch authoritative chunk + document metadata strictly owned by user_id
    chunk_rows = db.scalars(
        select(DocumentChunk)
        .options(selectinload(DocumentChunk.document))
        .where(
            and_(
                DocumentChunk.user_id == user_id,
                DocumentChunk.id.in_(ranked_ids),
            )
        )
    ).all()
    by_id = {c.id: c for c in chunk_rows}

    out: list[RetrievedChunk] = []
    for cid in ranked_ids:
        ch = by_id.get(cid)
        if not ch or not ch.document:
            continue
        out.append(
            RetrievedChunk(
                chunk_id=ch.id,
                document_id=ch.document_id,
                document_title=ch.document.title,
                original_filename=ch.document.original_filename,
                page_number=ch.page_number,
                report_date=ch.document.document_date.isoformat()
                if ch.document.document_date
                else None,
                section_label=ch.section_label,
                raw_text=ch.raw_text,
                rrf_score=round(rrf_scores[cid], 5),
                dense_score=round(dense_scores[cid], 4) if cid in dense_scores else None,
                keyword_score=round(kw_scores[cid], 4) if cid in kw_scores else None,
            )
        )
    return out
