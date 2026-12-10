import re
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.documents import _get_accessible_document
from app.core.dependencies import get_current_user
from app.db.models.clinical import ExtractedMedicalRecord, HealthParameter
from app.db.models.document import MedicalDocument
from app.db.models.rag import ChatMessage, ChatSession, SourceCitation
from app.db.models.user import User
from app.db.seed_parameters import seed_health_parameters
from app.db.session import get_db
from app.schemas.chat import (
    AskQuestionRequest,
    ChatMessageDTO,
    ChatSessionDTO,
    ChatSessionDetailDTO,
    CreateSessionRequest,
    IndexDocumentResponse,
    SourceCitationDTO,
)
from app.services.audit import log_audit
from app.services.extraction.llm_client import LLMClient, LLMUnavailableError
from app.services.rag.indexer import index_document_chunks
from app.services.rag.retriever import hybrid_retrieve_chunks
from app.services.rag.router import (
    classify_query_route,
    execute_analytical_comparison,
    execute_structured_lookup,
    gather_hybrid_summary_context,
)
from app.services.rag.sufficiency import measure_evidence_coverage
from app.services.rag.verifier import verify_grounded_answer

router = APIRouter(tags=["rag_assistant"])

CLINICAL_ASSISTANT_SYSTEM_PROMPT = """You are a grounded medical record assistant.
Answer the patient's question using ONLY the numbered source excerpts provided below.
Rules:
1. Cite every factual claim inline using [1], [2], etc., matching the source numbers.
2. Every sentence containing a number or measurement unit MUST include an inline [n] citation pointing to the exact source containing that number and unit.
3. Never invent lab values, dates, medications, or citations not present in the sources.
4. If the provided sources do not contain enough information to answer, state plainly that it could not be verified from the available records.
5. Report what the documents say objectively; do not diagnose or prescribe treatments."""


def _neutralize_directives(text: str) -> str:
    return re.sub(r"(?m)^\s*!!", "[!] ", text)


def _build_safety_footer(db: Session, user_id: uuid.UUID) -> dict:
    rows = db.scalars(
        select(ExtractedMedicalRecord).where(
            and_(
                ExtractedMedicalRecord.user_id == user_id,
                ExtractedMedicalRecord.record_type.in_(["allergy", "medication"]),
                ExtractedMedicalRecord.verification_status != "rejected",
            )
        )
    ).all()

    allergies = sorted(
        {
            f"{r.parameter_name_raw}{' (unconfirmed)' if r.verification_status != 'verified' else ''}"
            for r in rows
            if r.record_type == "allergy"
        }
    )
    medications = sorted(
        {
            f"{r.parameter_name_raw}"
            f"{f' {r.value_text}' if r.value_text and r.value_text != 'Prescribed' else ''}"
            f"{' (unconfirmed)' if r.verification_status != 'verified' else ''}"
            for r in rows
            if r.record_type == "medication"
        }
    )
    return {
        "allergies": allergies,
        "medications": medications,
        "note": "Organizes what your uploaded documents state. Discuss interpretation with your doctor.",
    }


def _to_message_dto(msg: ChatMessage, doc_map: dict[uuid.UUID, MedicalDocument]) -> ChatMessageDTO:
    cits: list[SourceCitationDTO] = []
    for c in msg.citations:
        d = doc_map.get(c.document_id)
        cits.append(
            SourceCitationDTO(
                id=c.id,
                document_id=c.document_id,
                document_title=d.title if d else "Medical Document",
                original_filename=d.original_filename if d else None,
                page_number=c.page_number,
                chunk_id=c.chunk_id,
                quote_excerpt=c.quote_excerpt,
                relevance_score=c.relevance_score,
            )
        )
    return ChatMessageDTO(
        id=msg.id,
        session_id=msg.session_id,
        role=msg.role,
        content=msg.content,
        route_taken=msg.route_taken,
        verification_status=msg.verification_status,
        analytical_payload=msg.analytical_payload,
        created_at=msg.created_at,
        citations=cits,
    )


def _persist_direct_route_message(
    db: Session,
    *,
    session_id: uuid.UUID,
    answer: str,
    route_taken: str,
    verification_status: str,
    analytical_payload: dict,
    citation_dicts: list[dict],
) -> ChatMessageDTO:
    assistant_msg = ChatMessage(
        session_id=session_id,
        role="assistant",
        content=answer,
        route_taken=route_taken,
        verification_status=verification_status,
        analytical_payload=analytical_payload,
    )
    db.add(assistant_msg)
    db.flush()

    doc_map: dict[uuid.UUID, MedicalDocument] = {}
    for c in citation_dicts:
        did = c["document_id"] if isinstance(c["document_id"], uuid.UUID) else uuid.UUID(str(c["document_id"]))
        db.add(
            SourceCitation(
                message_id=assistant_msg.id,
                document_id=did,
                page_number=int(c["page_number"]),
                chunk_id=c.get("chunk_id"),
                quote_excerpt=str(c["quote_excerpt"])[:500],
                relevance_score=c.get("relevance_score"),
            )
        )
        doc_map[did] = MedicalDocument(
            id=did,
            title=str(c.get("document_title") or "Document"),
            original_filename=c.get("original_filename"),
        )

    db.commit()
    db.refresh(assistant_msg)
    return _to_message_dto(assistant_msg, doc_map)


@router.post("/rag/documents/{document_id}/index", response_model=IndexDocumentResponse)
def reindex_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndexDocumentResponse:
    doc = _get_accessible_document(
        db, document_id=document_id, user_id=current_user.id, require_owner=True
    )
    count = index_document_chunks(db, document=doc)
    return IndexDocumentResponse(document_id=doc.id, chunks_indexed=count)


@router.get("/chat/sessions", response_model=list[ChatSessionDTO])
def list_chat_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ChatSessionDTO]:
    sessions = db.scalars(
        select(ChatSession)
        .where(ChatSession.user_id == current_user.id)
        .order_by(desc(ChatSession.updated_at))
    ).all()
    return [ChatSessionDTO.model_validate(s, from_attributes=True) for s in sessions]


@router.post("/chat/sessions", response_model=ChatSessionDTO, status_code=status.HTTP_201_CREATED)
def create_chat_session(
    payload: CreateSessionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionDTO:
    session = ChatSession(user_id=current_user.id, title=payload.title.strip())
    db.add(session)
    db.commit()
    db.refresh(session)
    return ChatSessionDTO.model_validate(session, from_attributes=True)


@router.get("/chat/sessions/{session_id}", response_model=ChatSessionDetailDTO)
def get_chat_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionDetailDTO:
    session = db.scalar(
        select(ChatSession)
        .options(selectinload(ChatSession.messages).selectinload(ChatMessage.citations))
        .where(and_(ChatSession.id == session_id, ChatSession.user_id == current_user.id))
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")

    msgs_sorted = sorted(session.messages, key=lambda m: m.created_at)
    doc_ids = {c.document_id for m in msgs_sorted for c in m.citations}
    doc_map = (
        {
            d.id: d
            for d in db.scalars(select(MedicalDocument).where(MedicalDocument.id.in_(doc_ids))).all()
        }
        if doc_ids
        else {}
    )
    return ChatSessionDetailDTO(
        id=session.id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        messages=[_to_message_dto(m, doc_map) for m in msgs_sorted],
    )


@router.delete("/chat/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    session = db.scalar(
        select(ChatSession).where(
            and_(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        )
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
    db.delete(session)
    db.commit()


@router.post("/chat/sessions/{session_id}/ask", response_model=ChatMessageDTO)
async def ask_assistant(
    session_id: uuid.UUID,
    payload: AskQuestionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatMessageDTO:
    session = db.scalar(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(and_(ChatSession.id == session_id, ChatSession.user_id == current_user.id))
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")

    seed_health_parameters(db)
    parameters = list(db.scalars(select(HealthParameter)).all())

    question = payload.question.strip()
    user_msg = ChatMessage(session_id=session.id, role="user", content=question)
    db.add(user_msg)
    if session.title == "New Medical Consultation" and len(session.messages) == 0:
        session.title = question[:80]
    db.flush()

    safety_footer = _build_safety_footer(db, current_user.id)
    decision = classify_query_route(question, parameters)

    # 1. Direct Analytical Comparison (Pandas)
    if decision.route == "analytical_comparison":
        comp = execute_analytical_comparison(db, user_id=current_user.id, decision=decision)
        if comp:
            dto = _persist_direct_route_message(
                db,
                session_id=session.id,
                answer=comp["answer"],
                route_taken="analytical_comparison",
                verification_status="verified_pandas",
                analytical_payload={
                    "comparison_rows": comp["comparison_rows"],
                    "safety_footer": safety_footer,
                },
                citation_dicts=comp["citations"],
            )
            log_audit(
                db,
                user_id=current_user.id,
                action="assistant.ask",
                resource_type="chat_session",
                resource_id=str(session.id),
                request=request,
            )
            return dto

    # 2. Direct Structured Lookup (SQL)
    structured_bonus_rows: list[dict] | None = None
    if decision.route == "structured_lookup":
        sql_res = execute_structured_lookup(db, user_id=current_user.id, decision=decision)
        if sql_res and not decision.is_compound:
            dto = _persist_direct_route_message(
                db,
                session_id=session.id,
                answer=sql_res["answer"],
                route_taken="structured_lookup",
                verification_status="verified_sql",
                analytical_payload={
                    "structured_rows": sql_res["structured_rows"],
                    "safety_footer": safety_footer,
                },
                citation_dicts=sql_res["citations"],
            )
            log_audit(
                db,
                user_id=current_user.id,
                action="assistant.ask",
                resource_type="chat_session",
                resource_id=str(session.id),
                request=request,
            )
            return dto
        if sql_res and decision.is_compound:
            structured_bonus_rows = sql_res["structured_rows"]

    # 3. Hybrid Summary or Semantic RAG (with compound fallback)
    route_taken = decision.route
    structured_summary_block = ""
    if decision.route == "hybrid_summary":
        structured_summary_block, hits = gather_hybrid_summary_context(
            db, user_id=current_user.id, question=question
        )
    else:
        if structured_bonus_rows is not None:
            route_taken = "hybrid_compound"
        else:
            route_taken = "semantic_rag"
        hits = hybrid_retrieve_chunks(
            db,
            user_id=current_user.id,
            query=question,
            top_k=6,
            document_id=payload.document_id,
        )

    if not hits and not structured_summary_block:
        dto = _persist_direct_route_message(
            db,
            session_id=session.id,
            answer=(
                "The requested information could not be verified from your available medical records. "
                "No matching document excerpts were found."
            ),
            route_taken=route_taken,
            verification_status="no_context",
            analytical_payload={"safety_footer": safety_footer},
            citation_dicts=[],
        )
        return dto

    coverage = measure_evidence_coverage(question, [h.raw_text for h in hits])
    coverage_note = (
        f"\nNOTE: These words from the question did not appear in the retrieved sources: "
        f"{', '.join(coverage.missing_terms)}. If the sources do not address the question, "
        f"state plainly that it could not be verified from the available records.\n"
        if coverage.weak and hits
        else ""
    )

    dated = sorted(
        [(idx, h.report_date) for idx, h in enumerate(hits, start=1) if h.report_date],
        key=lambda x: x[1],
        reverse=True,
    )
    timeline = (
        f"TIMELINE (newest first): {' > '.join(f'[{i}] {d}' for i, d in dated)}\n\n"
        if len(dated) > 1
        else ""
    )

    sources_block = "\n\n".join(
        f"[{i}] ({h.document_title} | {h.report_date or 'undated'} | Page {h.page_number}"
        f"{f' | {h.section_label}' if h.section_label else ''})\n"
        f"{_neutralize_directives(h.raw_text)}"
        for i, h in enumerate(hits, start=1)
    )

    structured_context_text = ""
    if structured_summary_block:
        structured_context_text = f"VALIDATED STRUCTURED RECORDS:\n{structured_summary_block}\n\n"
    elif structured_bonus_rows:
        structured_context_text = (
            "STRUCTURED RECORD ROWS:\n"
            + "\n".join(
                f"- {r['parameter']}: {r['value']} ({r['date']}, {r['document_title']} p.{r['page_number']})"
                for r in structured_bonus_rows
            )
            + "\n\n"
        )

    recent_history = sorted(session.messages, key=lambda m: m.created_at)[-6:]
    history_text = "\n".join(f"{m.role.upper()}: {m.content}" for m in recent_history)
    history_block = f"RECENT CONVERSATION:\n{history_text}\n\n" if history_text else ""

    user_prompt = (
        f"{timeline}{history_block}{structured_context_text}SOURCES:\n{sources_block}\n{coverage_note}\n"
        f"QUESTION: {question}\n\n"
        "Answer clearly using only the sources above, citing each factual statement with [n]."
    )

    source_dicts = [
        {
            "raw_text": h.raw_text,
            "report_date": h.report_date,
            "document_title": h.document_title,
            "page_number": h.page_number,
        }
        for h in hits
    ]

    verification_status = "verified_grounded"
    verification_details: dict | None = None
    llm = LLMClient()
    try:
        draft_answer = (
            await llm.complete_text(
                system_prompt=CLINICAL_ASSISTANT_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
        ).strip()

        ver = verify_grounded_answer(draft_answer, source_dicts)
        if ver.passed:
            answer_text = draft_answer
            verification_status = "verified_grounded"
            verification_details = {"used_citations": ver.used_citation_indices}
        else:
            verification_status = "unverified_withheld"
            verification_details = {
                "reason": ver.reason,
                "invalid_citations": ver.invalid_citations,
                "unverified_numbers": ver.unverified_numbers,
                "unverified_units": ver.unverified_units,
            }
            answer_text = (
                "The generated response was withheld because one or more numeric values, units, "
                "or citations could not be verified against the cited medical record excerpts. "
                "Please review the verified source excerpts directly below."
            )
    except (LLMUnavailableError, Exception):
        verification_status = "degraded_excerpts"
        if structured_summary_block:
            answer_text = (
                "Language model unavailable; showing validated records from PostgreSQL alongside retrieved document excerpts:\n\n"
                + structured_summary_block
            )
        else:
            answer_text = (
                "The language model is currently unavailable, so I cannot synthesize a natural-language summary. "
                "Below are the most relevant excerpts retrieved directly from your medical records:"
            )

    analytical_payload: dict = {
        "evidence_coverage": {
            "ratio": coverage.ratio,
            "weak": coverage.weak,
            "missing_terms": coverage.missing_terms,
        },
        "verification": verification_details,
        "safety_footer": safety_footer,
    }
    if structured_bonus_rows:
        analytical_payload["structured_rows"] = structured_bonus_rows

    dto = _persist_direct_route_message(
        db,
        session_id=session.id,
        answer=answer_text,
        route_taken=route_taken,
        verification_status=verification_status,
        analytical_payload=analytical_payload,
        citation_dicts=[
            {
                "document_id": h.document_id,
                "document_title": h.document_title,
                "original_filename": h.original_filename,
                "page_number": h.page_number,
                "chunk_id": h.chunk_id,
                "quote_excerpt": h.raw_text,
                "relevance_score": h.rrf_score,
            }
            for h in hits
        ],
    )

    log_audit(
        db,
        user_id=current_user.id,
        action="assistant.ask",
        resource_type="chat_session",
        resource_id=str(session.id),
        request=request,
    )
    return dto
