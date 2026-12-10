import io
import uuid
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app


def _make_sample_pdf(pages: int = 2) -> bytes:
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"Synthetic Lab Report - Page {i}\nHemoglobin: 13.5 g/dL")
    data = doc.tobytes()
    doc.close()
    return data


def _register_and_login(client: TestClient, email: str, full_name: str = "Test Patient") -> tuple[dict[str, str], str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": full_name,
            "birth_date": "1995-04-12",
            "sex_at_birth": "male",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    return headers, body["user"]["id"]


def test_auth_document_lifecycle_and_isolation():
    # Ensure DB is reachable; skip cleanly only if DB is down in isolated CI
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    with TestClient(app) as client:
        email_a = f"patient_a_{uuid.uuid4().hex[:8]}@example.com"
        email_b = f"patient_b_{uuid.uuid4().hex[:8]}@example.com"

        headers_a, user_a_id = _register_and_login(client, email_a, "Alice Patient")
        headers_b, _ = _register_and_login(client, email_b, "Bob Patient")

        # Unauthenticated requests must fail closed
        assert client.get("/api/v1/documents").status_code == 401

        # Upload a 2-page PDF as User A
        pdf_bytes = _make_sample_pdf(pages=2)
        upload_resp = client.post(
            "/api/v1/documents/upload",
            headers=headers_a,
            data={"category": "blood_test", "document_date": "2026-06-15", "title": "June CBC"},
            files=[("files", ("june_cbc.pdf", io.BytesIO(pdf_bytes), "application/pdf"))],
        )
        assert upload_resp.status_code == 201, upload_resp.text
        uploaded = upload_resp.json()["uploaded"]
        assert len(uploaded) == 1
        doc_id = uploaded[0]["id"]
        assert uploaded[0]["page_count"] == 2
        assert uploaded[0]["category"] == "blood_test"

        # Duplicate upload by same user is skipped cleanly
        dup_resp = client.post(
            "/api/v1/documents/upload",
            headers=headers_a,
            data={"category": "blood_test"},
            files=[("files", ("june_cbc_copy.pdf", io.BytesIO(pdf_bytes), "application/pdf"))],
        )
        assert dup_resp.status_code == 201
        assert len(dup_resp.json()["uploaded"]) == 0
        assert len(dup_resp.json()["skipped_duplicates"]) == 1

        # Invalid file magic bytes rejected (415)
        bad_resp = client.post(
            "/api/v1/documents/upload",
            headers=headers_a,
            data={"category": "other"},
            files=[("files", ("evil.pdf", io.BytesIO(b"not a pdf at all"), "application/pdf"))],
        )
        assert bad_resp.status_code == 415

        # User B cannot see or access User A's document
        assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 403
        assert client.get(f"/api/v1/documents/{doc_id}/file", headers=headers_b).status_code == 403
        assert client.delete(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 403

        # User A can preview page 1 and page 2
        p1 = client.get(f"/api/v1/documents/{doc_id}/pages/1/preview", headers=headers_a)
        p2 = client.get(f"/api/v1/documents/{doc_id}/pages/2/preview", headers=headers_a)
        assert p1.status_code == 200 and p1.headers["content-type"] == "image/png"
        assert p2.status_code == 200 and p2.headers["content-type"] == "image/png"

        # Explicit share grants User B read-only access, still blocks delete
        share_resp = client.post(
            f"/api/v1/documents/{doc_id}/share",
            headers=headers_a,
            json={"target_email": email_b, "permission": "read"},
        )
        assert share_resp.status_code == 201
        assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 200
        assert client.delete(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 403

        # Audit logs recorded for User A
        audit_resp = client.get("/api/v1/auth/audit-logs", headers=headers_a)
        assert audit_resp.status_code == 200
        actions = {row["action"] for row in audit_resp.json()}
        assert "auth.register" in actions
        assert "document.upload" in actions
        assert "document.share" in actions

        # Cleanup: delete document and test users
        del_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=headers_a)
        assert del_resp.status_code == 204
        assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_a).status_code == 404

        db_cleanup = SessionLocal()
        try:
            db_cleanup.execute(text("DELETE FROM users WHERE email IN (:a, :b)"), {"a": email_a, "b": email_b})
            db_cleanup.commit()
        finally:
            db_cleanup.close()
