from datetime import date, datetime, timezone
import io
from types import SimpleNamespace
import uuid
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.models.clinical import HealthParameter
from app.db.seed_parameters import SEED_HEALTH_PARAMETERS
from app.db.session import SessionLocal
from app.main import app
from app.services.analytics.comparison import build_comparison_matrix, build_trend_series


def _fake_param_map() -> dict[str, HealthParameter]:
    return {p["id"]: HealthParameter(**p) for p in SEED_HEALTH_PARAMETERS}


def _make_rec(
    *,
    param_id: str | None,
    name_raw: str,
    val: float | None,
    unit: str | None,
    rep_date: date,
    doc_id: uuid.UUID,
    doc_title: str,
    page: int = 1,
    comparator: str | None = None,
    ref_low: float | None = None,
    ref_high: float | None = None,
    flag: str | None = None,
):
    return SimpleNamespace(
        id=uuid.uuid4(),
        parameter_id=param_id,
        parameter_name_raw=name_raw,
        record_type="lab_result",
        value_numeric=val,
        value_text=None,
        comparator=comparator,
        unit_raw=unit,
        ref_low=ref_low,
        ref_high=ref_high,
        abnormal_flag=flag,
        report_date=rep_date,
        document_id=doc_id,
        document=SimpleNamespace(title=doc_title, document_date=rep_date),
        page_number=page,
        source_quote=f"{name_raw}: {val} {unit or ''}",
        verification_status="verified",
        created_at=datetime.now(timezone.utc),
    )


def test_pandas_comparison_matrix_units_missing_and_exclusions():
    params = _fake_param_map()
    d_jan, d_mar, d_jun = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    records = [
        # Hemoglobin across 3 months
        _make_rec(param_id="hemoglobin", name_raw="Hemoglobin", val=11.2, unit="g/dL", rep_date=date(2026, 1, 10), doc_id=d_jan, doc_title="Jan Lab", ref_low=12.0, ref_high=16.0, flag="L"),
        _make_rec(param_id="hemoglobin", name_raw="Hemoglobin", val=11.8, unit="g/dL", rep_date=date(2026, 3, 15), doc_id=d_mar, doc_title="Mar Lab", ref_low=12.0, ref_high=16.0, flag="L"),
        _make_rec(param_id="hemoglobin", name_raw="Hemoglobin", val=12.4, unit="g/dL", rep_date=date(2026, 6, 20), doc_id=d_jun, doc_title="Jun Lab", ref_low=12.0, ref_high=16.0),
        # Glucose with mixed mmol/L -> mg/dL conversion
        _make_rec(param_id="glucose", name_raw="Glucose", val=110.0, unit="mg/dL", rep_date=date(2026, 1, 10), doc_id=d_jan, doc_title="Jan Lab"),
        _make_rec(param_id="glucose", name_raw="Glucose", val=5.5, unit="mmol/L", rep_date=date(2026, 3, 15), doc_id=d_mar, doc_title="Mar Lab"),
        _make_rec(param_id="glucose", name_raw="Glucose", val=98.0, unit="mg/dL", rep_date=date(2026, 6, 20), doc_id=d_jun, doc_title="Jun Lab"),
        # Creatinine missing in March
        _make_rec(param_id="creatinine", name_raw="Creatinine", val=0.9, unit="mg/dL", rep_date=date(2026, 1, 10), doc_id=d_jan, doc_title="Jan Lab"),
        _make_rec(param_id="creatinine", name_raw="Creatinine", val=1.0, unit="mg/dL", rep_date=date(2026, 6, 20), doc_id=d_jun, doc_title="Jun Lab"),
        # eGFR (non-trendable) and bound comparator (<0.01) must be excluded safely
        _make_rec(param_id="egfr", name_raw="eGFR", val=92.0, unit="mL/min/1.73m2", rep_date=date(2026, 1, 10), doc_id=d_jan, doc_title="Jan Lab"),
        _make_rec(param_id="tsh", name_raw="TSH", val=0.01, unit="mIU/L", comparator="<", rep_date=date(2026, 6, 20), doc_id=d_jun, doc_title="Jun Lab"),
    ]

    matrix = build_comparison_matrix(records, params)
    assert len(matrix["columns"]) == 3
    assert [c["report_date"] for c in matrix["columns"]] == [
        date(2026, 1, 10),
        date(2026, 3, 15),
        date(2026, 6, 20),
    ]

    hb_row = next(r for r in matrix["rows"] if r["parameter_id"] == "hemoglobin")
    assert hb_row["latest_vs_previous_abs"] == 0.6
    assert abs(hb_row["latest_vs_previous_pct"] - 5.08) < 0.05
    assert hb_row["latest_vs_earliest_abs"] == 1.2
    assert hb_row["range_status"] == "within_range"

    glu_row = next(r for r in matrix["rows"] if r["parameter_id"] == "glucose")
    mar_cell = glu_row["cells"][1]
    assert mar_cell["converted"] is True
    assert abs(mar_cell["value"] - 99.09) < 0.2

    cr_row = next(r for r in matrix["rows"] if r["parameter_id"] == "creatinine")
    assert cr_row["missing_count"] == 1
    assert cr_row["cells"][1]["missing"] is True

    # Excluded reasons surfaced
    ex_labels = {e["parameter_label"] for e in matrix["excluded"]}
    assert "eGFR" in ex_labels
    assert "TSH" in ex_labels

    # Zero baseline guard in trend series
    zero_recs = [
        _make_rec(param_id="esr", name_raw="ESR", val=0.0, unit="mm/h", rep_date=date(2026, 1, 10), doc_id=d_jan, doc_title="Jan Lab"),
        _make_rec(param_id="esr", name_raw="ESR", val=5.0, unit="mm/h", rep_date=date(2026, 6, 20), doc_id=d_jun, doc_title="Jun Lab"),
    ]
    esr_series = build_trend_series(zero_recs, params)
    assert esr_series[0]["delta"]["absolute_change"] == 5.0
    assert esr_series[0]["delta"]["percentage_change"] is None


def _pdf_with_text(text_body: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), text_body)
    data = doc.tobytes()
    doc.close()
    return data


def test_analytics_and_compare_api_end_to_end():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()

    with TestClient(app) as client:
        email = f"analytics_{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "StrongPassword123!",
                "full_name": "Priya Nair",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        pdf_jan = _pdf_with_text(
            "Patient Name: Priya Nair\nReport Date: 2026-01-15\n"
            "Hemoglobin: 11.2 g/dL (12.0-16.0) L\nGlucose: 110 mg/dL (70-99) H\n"
        )
        pdf_jun = _pdf_with_text(
            "Patient Name: Priya Nair\nReport Date: 2026-06-15\n"
            "Hemoglobin: 12.4 g/dL (12.0-16.0)\nGlucose: 98 mg/dL (70-99)\n"
        )

        doc_ids = []
        for fname, content in [("jan_report.pdf", pdf_jan), ("jun_report.pdf", pdf_jun)]:
            up = client.post(
                "/api/v1/documents/upload",
                headers=headers,
                data={"category": "blood_test"},
                files=[("files", (fname, io.BytesIO(content), "application/pdf"))],
            )
            assert up.status_code == 201
            doc_id = up.json()["uploaded"][0]["id"]
            doc_ids.append(doc_id)
            ext = client.post(
                f"/api/v1/records/documents/{doc_id}/extract?use_llm=false",
                headers=headers,
            )
            assert ext.status_code == 200

        dash = client.get("/api/v1/analytics/dashboard", headers=headers)
        assert dash.status_code == 200
        d_body = dash.json()
        assert d_body["total_documents"] == 2
        assert d_body["verified_parameters"] >= 4
        assert d_body["abnormal_count"] >= 2

        trends = client.get(
            "/api/v1/analytics/trends",
            headers=headers,
            params={"parameter_id": "hemoglobin"},
        )
        assert trends.status_code == 200
        t_list = trends.json()
        assert len(t_list) == 1
        assert t_list[0]["delta"]["absolute_change"] == 1.2
        assert t_list[0]["points"][0]["page_number"] == 1

        comp = client.get("/api/v1/analytics/compare", headers=headers)
        assert comp.status_code == 200
        c_body = comp.json()
        assert len(c_body["columns"]) == 2
        hb = next(r for r in c_body["rows"] if r["parameter_id"] == "hemoglobin")
        assert hb["latest_vs_previous_abs"] == 1.2

        for did in doc_ids:
            client.delete(f"/api/v1/documents/{did}", headers=headers)
        db_clean = SessionLocal()
        try:
            db_clean.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
            db_clean.commit()
        finally:
            db_clean.close()
