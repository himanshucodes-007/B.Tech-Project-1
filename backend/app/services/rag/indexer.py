import uuid
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.document import DocumentPage, MedicalDocument
from app.db.models.rag import DocumentChunk
from app.services.rag.chunker import chunk_document_pages
from app.services.rag.embedder import embed_texts
from app.services.rag.qdrant_store import delete_document_vectors, upsert_document_vectors


def index_document_chunks(
    db: Session,
    *,
    document: MedicalDocument,
) -> int:
    """
    Chunk a document's extracted pages, persist DocumentChunk rows with PostgreSQL
    tsvector, generate Sentence Transformer embeddings, and upsert into Qdrant.
    """
    pages = db.scalars(
        select(DocumentPage)
        .where(DocumentPage.document_id == document.id)
        .order_by(DocumentPage.page_number)
    ).all()

    page_pairs = [(p.page_number, p.combined_text or "") for p in pages]
    drafts = chunk_document_pages(
        page_pairs,
        document_title=document.title,
        category=document.category,
        report_date_str=document.document_date.isoformat() if document.document_date else None,
    )

    # Clear prior chunks in Postgres and Qdrant for idempotent re-indexing
    old_chunks = db.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document.id)
    ).all()
    for ch in old_chunks:
        db.delete(ch)
    db.flush()

    try:
        delete_document_vectors(user_id=document.user_id, document_id=document.id)
    except Exception:
        # Allow DB chunking even if Qdrant is temporarily unreachable
        pass

    if not drafts:
        db.commit()
        return 0

    vectors = embed_texts([d.embedded_text for d in drafts])
    qdrant_points: list[tuple[str, list[float], dict]] = []

    for draft, vec in zip(drafts, vectors):
        chunk_id = uuid.uuid4()
        point_id = str(chunk_id)
        db.add(
            DocumentChunk(
                id=chunk_id,
                user_id=document.user_id,
                document_id=document.id,
                page_number=draft.page_number,
                chunk_index=draft.chunk_index,
                section_label=draft.section_label,
                raw_text=draft.raw_text,
                embedded_text=draft.embedded_text,
                token_count=draft.token_count,
                qdrant_point_id=point_id,
                search_vector=func.to_tsvector("english", draft.embedded_text),
            )
        )
        qdrant_points.append(
            (
                point_id,
                vec,
                {
                    "chunk_id": str(chunk_id),
                    "user_id": str(document.user_id),
                    "document_id": str(document.id),
                    "document_title": document.title,
                    "category": document.category,
                    "report_date": document.document_date.isoformat()
                    if document.document_date
                    else None,
                    "page_number": draft.page_number,
                    "section_label": draft.section_label,
                },
            )
        )

    db.commit()
    upsert_document_vectors(points=qdrant_points)
    return len(drafts)
