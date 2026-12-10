import io
import uuid
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.services.rag.chunker import chunk_document_pages
from app.services.rag.retriever import hybrid_retrieve_chunks


def test_chunker_preserves_page_boundaries_and_sections():
    pages = [
        (1, "ALLERGIES\nPenicillin - severe rash\nMEDICATIONS\nMetformin 500 mg daily"),
        (2, "LABORATORY RESULTS\nVitamin D: 18 ng/mL (30-100) L\nHemoglobin: 13.1 g/dL"),
    ]
    chunks = chunk_document_pages(
        pages,
        document_title="Annual Checkup",
        category="medical_summary",
        report_date_str="2026-06-10",
    )
    assert len(chunks) >= 2
    page1_chunks = [c for c in chunks if c.page_number == 1]
    page2_chunks = [c for c in chunks if c.page_number == 2]
    assert page1_chunks and page2_chunks
    assert all("Vitamin D" not in c.raw_text for c in page1_chunks)
    assert any("2026-06-10" in c.embedded_text and "Page 2" in c.embedded_text for c in page2_chunks)


def _two_page_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 60),
        "Patient Name: Rohan Verma\n"
        "Report Date: 2026-04-20\n"
        "MEDICATIONS\n"
        "Medication: Metformin 500 mg twice daily\n",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (50, 60),
        "LABORATORY RESULTS\n"
        "Vitamin D: 18 ng/mL (30-100) L\n"
        "Hemoglobin: 13.4 g/dL (13.0-17.0)\n",
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_rag_indexing_qdrant_user_isolation_and_chat_persistence(monkeypatch):
    # Use deterministic fast hash embeddings + mock LLM for offline CI repeatability
    monkeypatch.setenv("EMBEDDING_MODEL", "hash-test")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    try:
        with TestClient(app) as client:
            email_a = f"rag_a_{uuid.uuid4().hex[:8]}@example.com"
            email_b = f"rag_b_{uuid.uuid4().hex[:8]}@example.com"

            reg_a = client.post(
                "/api/v1/auth/register",
                json={"email": email_a, "password": "StrongPassword123!", "full_name": "Rohan Verma"},
            )
            reg_b = client.post(
                "/api/v1/auth/register",
                json={"email": email_b, "password": "StrongPassword123!", "full_name": "Other User"},
            )
            assert reg_a.status_code == 201 and reg_b.status_code == 201
            user_a_id = uuid.UUID(reg_a.json()["user"]["id"])
            user_b_id = uuid.UUID(reg_b.json()["user"]["id"])
            headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
            headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

            # Upload & extract 2-page PDF as User A (auto-indexes into Postgres FTS + Qdrant)
            up = client.post(
                "/api/v1/documents/upload",
                headers=headers_a,
                data={"category": "lab_report"},
                files=[("files", ("annual_labs.pdf", io.BytesIO(_two_page_pdf()), "application/pdf"))],
            )
            assert up.status_code == 201
            doc_id = up.json()["uploaded"][0]["id"]

            ext = client.post(
                f"/api/v1/records/documents/{doc_id}/extract?use_llm=false",
                headers=headers_a,
            )
            assert ext.status_code == 200

            # Direct hybrid retrieval check: User A finds Page 2 Vitamin D; User B gets zero results
            db_check = SessionLocal()
            try:
                hits_a = hybrid_retrieve_chunks(
                    db_check, user_id=user_a_id, query="What is my Vitamin D level?", top_k=4
                )
                assert len(hits_a) >= 1
                assert any(h.page_number == 2 and "Vitamin D" in h.raw_text for h in hits_a)

                hits_b = hybrid_retrieve_chunks(
                    db_check, user_id=user_b_id, query="What is my Vitamin D level?", top_k=4
                )
                assert hits_b == []
            finally:
                db_check.close()

            # Chat session + /ask persists messages and page-level SourceCitations
            sess_resp = client.post(
                "/api/v1/chat/sessions",
                headers=headers_a,
                json={"title": "Vitamin D Check"},
            )
            assert sess_resp.status_code == 201
            sess_id = sess_resp.json()["id"]

            ask_resp = client.post(
                f"/api/v1/chat/sessions/{sess_id}/ask",
                headers=headers_a,
                json={"question": "Explain what my annual lab report says about Vitamin D."},
            )
            assert ask_resp.status_code == 200, ask_resp.text
            msg = ask_resp.json()
            assert msg["verification_status"] == "degraded_excerpts"
            assert len(msg["citations"]) >= 1
            assert any(c["page_number"] == 2 and c["document_id"] == doc_id for c in msg["citations"])

            # User B cannot read User A's chat session
            assert client.get(f"/api/v1/chat/sessions/{sess_id}", headers=headers_b).status_code == 404

            # Cleanup
            client.delete(f"/api/v1/chat/sessions/{sess_id}", headers=headers_a)
            client.delete(f"/api/v1/documents/{doc_id}", headers=headers_a)

            db_clean = SessionLocal()
            try:
                db_clean.execute(text("DELETE FROM users WHERE email IN (:a, :b)"), {"a": email_a, "b": email_b})
                db_clean.commit()
            finally:
                db_clean.close()
    finally:
        get_settings.cache_clear()
