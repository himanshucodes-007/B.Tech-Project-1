import io
import uuid
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.services.extraction.llm_client import LLMClient
from app.services.rag.sufficiency import measure_evidence_coverage
from app.services.rag.verifier import verify_grounded_answer


def test_verifier_passes_valid_and_rejects_misattribution_units_and_hallucinations():
    sources = [
        {
            "raw_text": "Hemoglobin: 12.4 g/dL (12.0-16.0)",
            "report_date": "2026-06-15",
            "document_title": "June Blood",
            "page_number": 1,
        },
        {
            "raw_text": "Glucose: 98 mg/dL (70-99)",
            "report_date": "2026-06-15",
            "document_title": "June Blood",
            "page_number": 2,
        },
    ]

    ok = verify_grounded_answer(
        "Your hemoglobin was 12.4 g/dL [1] and your glucose was 98 mg/dL [2].",
        sources,
    )
    assert ok.passed is True
    assert ok.status == "verified_grounded"

    # Cross-chunk misattribution: 98 mg/dL belongs to [2], not [1]
    misattributed = verify_grounded_answer("Your glucose was 98 mg/dL [1].", sources)
    assert misattributed.passed is False
    assert misattributed.status == "unverified_withheld"
    assert "98" in misattributed.unverified_numbers

    # Fabricated unit (mmol/L instead of mg/dL)
    bad_unit = verify_grounded_answer("Your glucose was 98 mmol/L [2].", sources)
    assert bad_unit.passed is False
    assert "mmol/l" in bad_unit.unverified_units

    # Fabricated number
    bad_num = verify_grounded_answer("Your hemoglobin was 15.9 g/dL [1].", sources)
    assert bad_num.passed is False
    assert "15.9" in bad_num.unverified_numbers

    # Nonexistent citation index [9]
    bad_cit = verify_grounded_answer("Your hemoglobin was 12.4 g/dL [9].", sources)
    assert bad_cit.passed is False
    assert bad_cit.invalid_citations == [9]

    # Numeric sentence missing inline [n] citation
    uncited = verify_grounded_answer("Your hemoglobin was 12.4 g/dL.", sources)
    assert uncited.passed is False
    assert len(uncited.uncited_numeric_sentences) == 1


def test_evidence_coverage_flags_off_corpus_terms():
    cov = measure_evidence_coverage(
        "What did my cardiologist say about echocardiogram?",
        ["Hemoglobin: 12.4 g/dL, Glucose: 98 mg/dL"],
    )
    assert cov.weak is True
    assert "cardiologist" in cov.missing_terms
    assert "echocardiogram" in cov.missing_terms


def _sample_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 60),
        "Patient Name: Kavita Rao\nReport Date: 2026-06-15\n"
        "Hemoglobin: 12.4 g/dL (12.0-16.0)\n"
        "Medication: Metformin 500 mg daily\n",
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_ask_endpoint_verifies_grounded_and_withholds_hallucinated(monkeypatch):
    monkeypatch.setenv("EMBEDDING_MODEL", "hash-test")
    get_settings.cache_clear()

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    try:
        with TestClient(app) as client:
            email = f"verify_{uuid.uuid4().hex[:8]}@example.com"
            reg = client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "StrongPassword123!", "full_name": "Kavita Rao"},
            )
            assert reg.status_code == 201
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            up = client.post(
                "/api/v1/documents/upload",
                headers=headers,
                data={"category": "blood_test"},
                files=[("files", ("blood_june.pdf", io.BytesIO(_sample_pdf()), "application/pdf"))],
            )
            doc_id = up.json()["uploaded"][0]["id"]
            client.post(f"/api/v1/records/documents/{doc_id}/extract?use_llm=false", headers=headers)

            sess = client.post("/api/v1/chat/sessions", headers=headers, json={"title": "Verify Test"}).json()
            sess_id = sess["id"]

            # Case 1: LLM returns properly grounded answer
            async def _grounded_llm(self, *, system_prompt: str, user_prompt: str, timeout: float = 45.0) -> str:
                return "Your hemoglobin was 12.4 g/dL on 2026-06-15 [1]."

            monkeypatch.setattr(LLMClient, "complete_text", _grounded_llm)
            ok_resp = client.post(
                f"/api/v1/chat/sessions/{sess_id}/ask",
                headers=headers,
                json={"question": "Explain what my report says about my hemoglobin result."},
            )
            assert ok_resp.status_code == 200
            ok_body = ok_resp.json()
            assert ok_body["verification_status"] == "verified_grounded"
            assert "12.4 g/dL" in ok_body["content"]
            assert ok_body["analytical_payload"]["safety_footer"]["medications"]

            # Case 2: LLM hallucinates an unverified value (19.9 g/dL) -> withheld
            async def _hallucinated_llm(self, *, system_prompt: str, user_prompt: str, timeout: float = 45.0) -> str:
                return "Your hemoglobin was 19.9 g/dL [1]."

            monkeypatch.setattr(LLMClient, "complete_text", _hallucinated_llm)
            bad_resp = client.post(
                f"/api/v1/chat/sessions/{sess_id}/ask",
                headers=headers,
                json={"question": "Explain what my report says about my hemoglobin result."},
            )
            assert bad_resp.status_code == 200
            bad_body = bad_resp.json()
            assert bad_body["verification_status"] == "unverified_withheld"
            assert "19.9" not in bad_body["content"]
            assert len(bad_body["citations"]) >= 1

            client.delete(f"/api/v1/chat/sessions/{sess_id}", headers=headers)
            client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
            db_clean = SessionLocal()
            try:
                db_clean.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
                db_clean.commit()
            finally:
                db_clean.close()
    finally:
        get_settings.cache_clear()
