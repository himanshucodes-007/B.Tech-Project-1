import io
import uuid
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.db.models.clinical import HealthParameter
from app.db.seed_parameters import SEED_HEALTH_PARAMETERS
from app.db.session import SessionLocal
from app.main import app
from app.services.rag.router import classify_query_route


def test_query_route_classification():
    params = [HealthParameter(**p) for p in SEED_HEALTH_PARAMETERS]

    r1 = classify_query_route("What was my hemoglobin level in June?", params)
    assert r1.route == "structured_lookup"
    assert r1.parameter_id == "hemoglobin"
    assert r1.months_mentioned == [6]
    assert r1.is_compound is False

    r2 = classify_query_route("How much did my hemoglobin change between January and June?", params)
    assert r2.route == "analytical_comparison"
    assert r2.parameter_id == "hemoglobin"
    assert r2.months_mentioned == [1, 6]

    r3 = classify_query_route("What does mild hepatomegaly in my ultrasound report mean?", params)
    assert r3.route == "semantic_rag"

    r4 = classify_query_route("Summarize my medical history from the uploaded documents.", params)
    assert r4.route == "hybrid_summary"

    r5 = classify_query_route("What medications am I taking and why?", params)
    assert r5.route == "structured_lookup"
    assert r5.record_type == "medication"
    assert r5.is_compound is True


def _make_pdf(body: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), body)
    data = doc.tobytes()
    doc.close()
    return data


def test_end_to_end_hybrid_routing_sql_pandas_and_summary(monkeypatch):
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
            email = f"router_{uuid.uuid4().hex[:8]}@example.com"
            reg = client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "StrongPassword123!", "full_name": "Neha Kapoor"},
            )
            assert reg.status_code == 201
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            jan_pdf = _make_pdf(
                "Patient Name: Neha Kapoor\nReport Date: 2026-01-10\n"
                "Hemoglobin: 11.2 g/dL (12.0-16.0) L\n"
                "Medication: Metformin 500 mg daily\n"
            )
            jun_pdf = _make_pdf(
                "Patient Name: Neha Kapoor\nReport Date: 2026-06-15\n"
                "Hemoglobin: 12.4 g/dL (12.0-16.0)\n"
                "Impression: Mild fatty liver noted on ultrasound.\n"
            )

            doc_ids = []
            for fname, content in [("jan.pdf", jan_pdf), ("jun.pdf", jun_pdf)]:
                up = client.post(
                    "/api/v1/documents/upload",
                    headers=headers,
                    data={"category": "blood_test"},
                    files=[("files", (fname, io.BytesIO(content), "application/pdf"))],
                )
                did = up.json()["uploaded"][0]["id"]
                doc_ids.append(did)
                client.post(f"/api/v1/records/documents/{did}/extract?use_llm=false", headers=headers)

            sess_id = client.post(
                "/api/v1/chat/sessions", headers=headers, json={"title": "Routing Test"}
            ).json()["id"]

            # 1. SQL lookup route
            sql_q = client.post(
                f"/api/v1/chat/sessions/{sess_id}/ask",
                headers=headers,
                json={"question": "What was my hemoglobin level in June?"},
            )
            assert sql_q.status_code == 200
            b1 = sql_q.json()
            assert b1["route_taken"] == "structured_lookup"
            assert b1["verification_status"] == "verified_sql"
            assert "12.4 g/dL" in b1["content"]
            assert b1["analytical_payload"]["structured_rows"][0]["page_number"] == 1

            # 2. Pandas analytical comparison route
            cmp_q = client.post(
                f"/api/v1/chat/sessions/{sess_id}/ask",
                headers=headers,
                json={"question": "How much did my hemoglobin change between January and June?"},
            )
            assert cmp_q.status_code == 200
            b2 = cmp_q.json()
            assert b2["route_taken"] == "analytical_comparison"
            assert b2["verification_status"] == "verified_pandas"
            comp_row = b2["analytical_payload"]["comparison_rows"][0]
            assert comp_row["abs_change"] == 1.2
            assert abs(comp_row["pct_change"] - 10.71) < 0.05
            assert len(b2["citations"]) == 2

            # 3. Hybrid summary route
            sum_q = client.post(
                f"/api/v1/chat/sessions/{sess_id}/ask",
                headers=headers,
                json={"question": "Summarize my medical history from the uploaded documents."},
            )
            assert sum_q.status_code == 200
            b3 = sum_q.json()
            assert b3["route_taken"] == "hybrid_summary"
            assert "Hemoglobin" in b3["content"]
            assert len(b3["citations"]) >= 1

            client.delete(f"/api/v1/chat/sessions/{sess_id}", headers=headers)
            for did in doc_ids:
                client.delete(f"/api/v1/documents/{did}", headers=headers)
            db_clean = SessionLocal()
            try:
                db_clean.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
                db_clean.commit()
            finally:
                db_clean.close()
    finally:
        get_settings.cache_clear()
