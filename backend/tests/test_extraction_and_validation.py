from datetime import date
import io
import uuid
import numpy as np
import cv2
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.seed_parameters import SEED_HEALTH_PARAMETERS
from app.db.session import SessionLocal
from app.main import app
from app.services.ocr.image_preproc import preprocess_for_ocr
from app.services.validation.dates import check_date_sanity, parse_date
from app.services.validation.quote_gate import check_quote
from app.services.validation.units import convert_to_canonical
from app.services.validation.validator import RawExtractedItem, validate_extracted_item


def test_quote_gate_verifies_verbatim_and_rejects_fabricated_numbers():
    source = ["Patient: Alice Patient\nHemoglobin: 12.4 g/dL (12.0-16.0)\nGlucose: 105 mg/dL"]

    ok = check_quote("Hemoglobin: 12.4 g/dL (12.0-16.0)", source)
    assert ok.passed is True
    assert ok.verdict == "exact"

    # Transposed/fabricated digit must be caught and rejected
    bad_num = check_quote("Hemoglobin: 14.2 g/dL", source)
    assert bad_num.passed is False
    assert "14.2" in bad_num.missing_numbers

    # Two-word diagnosis requires contiguous exact match
    diag_ok = check_quote("Acute appendicitis", ["Impression: Acute appendicitis confirmed."])
    assert diag_ok.passed is True
    diag_far = check_quote("Acute appendicitis", ["Acute onset pain, rule out appendicitis."])
    assert diag_far.passed is False


def test_unit_conversion_and_date_sanity():
    # HbA1c IFCC mmol/mol -> NGSP %
    hba1c = convert_to_canonical(48.0, "mmol/mol", "hba1c", "%")
    assert hba1c is not None
    assert abs(hba1c.value - 6.54) < 0.05

    # Glucose mmol/L -> mg/dL
    glu = convert_to_canonical(5.5, "mmol/L", "glucose", "mg/dL")
    assert glu is not None
    assert abs(glu.value - 99.09) < 0.2

    # Incompatible unit returns None instead of guessing
    assert convert_to_canonical(12.0, "apples", "hemoglobin", "g/dL") is None

    # Date sanity & ambiguity
    amb = parse_date("03/04/2025", convention=None)
    assert amb.iso_date is None and amb.reason == "ambiguous_no_convention"
    dmy = parse_date("03/04/2025", convention="DMY")
    assert dmy.iso_date == date(2025, 4, 3)
    sane, reason = check_date_sanity(date(2099, 1, 1), birth_date=date(1990, 1, 1))
    assert sane is False and reason == "future"


def test_flag_range_mismatch_and_opencv_preprocessing():
    class FakeParam:
        id = "calcium"
        canonical_name = "Calcium"
        canonical_unit = "mg/dL"
        aliases = ["calcium", "ca"]
        plausible_min = 3.0
        plausible_max = 20.0

    # Value 8.4 is below 8.6-10.2 with no flag -> must be flagged pending_review
    res = validate_extracted_item(
        RawExtractedItem(
            record_type="lab_result",
            parameter_name_raw="Calcium",
            value_raw="8.4",
            unit_raw="mg/dL",
            ref_range_raw="8.6-10.2",
            abnormal_flag=None,
            page_number=1,
            source_quote="Calcium: 8.4 mg/dL 8.6-10.2",
        ),
        page_sources=["Calcium: 8.4 mg/dL 8.6-10.2"],
        parameters=[FakeParam()],
    )
    assert res.verification_status == "pending_review"
    assert any(f.reason_code == "flag_range_mismatch" for f in res.flags)

    # OpenCV preprocessing works on a synthetic image
    canvas = np.full((300, 600, 3), 255, dtype=np.uint8)
    cv2.putText(canvas, "Hemoglobin 13.1 g/dL", (30, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    _, raw_png = cv2.imencode(".png", canvas)
    processed = preprocess_for_ocr(raw_png.tobytes())
    assert processed.startswith(b"\x89PNG")


def _build_lab_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 60),
        "Patient Name: Alice Tester\n"
        "Laboratory: City Diagnostics\n"
        "Report Date: 2026-06-15\n"
        "Hemoglobin: 12.4 g/dL (12.0-16.0)\n"
        "Glucose: 112 mg/dL (70-99) H\n"
        "Creatinine: 88.4 umol/L (50-110)\n"
        "Potassium: 4.1\n",  # Missing unit -> should trigger review
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_end_to_end_extraction_review_and_correction():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    with TestClient(app) as client:
        email = f"extract_user_{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "StrongPassword123!",
                "full_name": "Alice Tester",
                "birth_date": "1992-01-10",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        pdf_bytes = _build_lab_pdf()
        up = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            data={"category": "blood_test"},
            files=[("files", ("lab_june.pdf", io.BytesIO(pdf_bytes), "application/pdf"))],
        )
        assert up.status_code == 201
        doc_id = up.json()["uploaded"][0]["id"]

        # Run deterministic extraction (use_llm=false so test is deterministic & offline-safe)
        ext = client.post(
            f"/api/v1/records/documents/{doc_id}/extract?use_llm=false",
            headers=headers,
        )
        assert ext.status_code == 200, ext.text
        ext_body = ext.json()
        assert ext_body["extracted_count"] >= 4
        assert ext_body["verified_count"] >= 3
        assert ext_body["pending_review_count"] >= 1

        # Verify records and canonical conversion (Creatinine 88.4 umol/L -> ~1.0 mg/dL)
        recs_resp = client.get("/api/v1/records", headers=headers, params={"document_id": doc_id})
        assert recs_resp.status_code == 200
        recs = recs_resp.json()

        creat = next(r for r in recs if r["parameter_id"] == "creatinine")
        assert creat["verification_status"] == "verified"
        assert abs(creat["value_canonical"] - 1.0) < 0.05
        assert creat["unit_canonical"] == "mg/dL"
        assert creat["page_number"] == 1

        potassium = next(r for r in recs if r["parameter_id"] == "potassium")
        assert potassium["verification_status"] == "pending_review"

        # Open reviews contains missing_unit for Potassium
        rev_resp = client.get("/api/v1/records/reviews", headers=headers, params={"status": "open"})
        assert rev_resp.status_code == 200
        assert any(r["reason_code"] == "missing_unit" for r in rev_resp.json())

        # Manual correction adds unit and verifies Potassium
        patch_resp = client.patch(
            f"/api/v1/records/{potassium['id']}",
            headers=headers,
            json={"unit_raw": "mmol/L", "verification_status": "verified"},
        )
        assert patch_resp.status_code == 200
        patched = patch_resp.json()
        assert patched["verification_status"] == "verified"
        assert patched["value_canonical"] == 4.1
        assert patched["unit_canonical"] == "mmol/L"

        # Cleanup
        client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        db_clean = SessionLocal()
        try:
            db_clean.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
            db_clean.commit()
        finally:
            db_clean.close()


def test_live_image_ocr_extraction():
    from PIL import Image, ImageDraw, ImageFont

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    # Render a clean synthetic medical report PNG
    img = Image.new("RGB", (1400, 600), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=28)
    lines = [
        "Patient Name: Samira Patel",
        "Report Date: 2026-05-10",
        "Hemoglobin: 13.8 g/dL (12.0-16.0)",
        "Glucose: 98 mg/dL (70-99)",
    ]
    y = 60
    for line in lines:
        draw.text((60, y), line, fill="black", font=font)
        y += 65
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    with TestClient(app) as client:
        email = f"ocr_img_{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "StrongPassword123!",
                "full_name": "Samira Patel",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        up = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            data={"category": "scanned_document"},
            files=[("files", ("scan_report.png", io.BytesIO(png_bytes), "image/png"))],
        )
        assert up.status_code == 201
        doc_id = up.json()["uploaded"][0]["id"]

        ext = client.post(
            f"/api/v1/records/documents/{doc_id}/extract?use_llm=false",
            headers=headers,
        )
        assert ext.status_code == 200, ext.text
        ext_body = ext.json()
        assert ext_body["processing_status"] in {"extracted", "needs_review"}
        assert ext_body["extracted_count"] >= 2

        pages_resp = client.get(f"/api/v1/records/documents/{doc_id}/pages", headers=headers)
        assert pages_resp.status_code == 200
        page_info = pages_resp.json()[0]
        assert page_info["extraction_method"] == "ocr"
        assert "13.8" in (page_info["ocr_text"] or "")

        recs_resp = client.get("/api/v1/records", headers=headers, params={"document_id": doc_id})
        assert recs_resp.status_code == 200
        recs = recs_resp.json()
        hb = next(r for r in recs if r["parameter_id"] == "hemoglobin")
        assert hb["value_numeric"] == 13.8

        client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        db_clean = SessionLocal()
        try:
            db_clean.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
            db_clean.commit()
        finally:
            db_clean.close()
