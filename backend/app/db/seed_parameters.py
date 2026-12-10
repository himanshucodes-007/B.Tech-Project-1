from sqlalchemy.orm import Session
from app.db.models.clinical import HealthParameter

SEED_HEALTH_PARAMETERS: list[dict] = [
    {"id": "hemoglobin", "canonical_name": "Hemoglobin", "loinc_code": "718-7", "category": "hematology", "canonical_unit": "g/dL", "plausible_min": 2.0, "plausible_max": 25.0, "is_trendable": True, "aliases": ["hemoglobin", "haemoglobin", "hgb", "hb"]},
    {"id": "hematocrit", "canonical_name": "Hematocrit", "loinc_code": "4544-3", "category": "hematology", "canonical_unit": "%", "plausible_min": 5.0, "plausible_max": 75.0, "is_trendable": True, "aliases": ["hematocrit", "haematocrit", "hct", "pcv"]},
    {"id": "wbc", "canonical_name": "White Blood Cell Count", "loinc_code": "6690-2", "category": "hematology", "canonical_unit": "10*3/uL", "plausible_min": 0.1, "plausible_max": 200.0, "is_trendable": True, "aliases": ["wbc", "white blood cell count", "white cell count", "leukocytes", "leucocytes", "tlc"]},
    {"id": "rbc", "canonical_name": "Red Blood Cell Count", "loinc_code": "789-8", "category": "hematology", "canonical_unit": "10*6/uL", "plausible_min": 0.5, "plausible_max": 10.0, "is_trendable": True, "aliases": ["rbc", "red blood cell count", "erythrocytes"]},
    {"id": "platelets", "canonical_name": "Platelet Count", "loinc_code": "777-3", "category": "hematology", "canonical_unit": "10*3/uL", "plausible_min": 1.0, "plausible_max": 2000.0, "is_trendable": True, "aliases": ["platelets", "platelet count", "plt", "thrombocytes"]},
    {"id": "mcv", "canonical_name": "Mean Corpuscular Volume", "loinc_code": "787-2", "category": "hematology", "canonical_unit": "fL", "plausible_min": 40.0, "plausible_max": 150.0, "is_trendable": True, "aliases": ["mcv", "mean corpuscular volume"]},
    {"id": "glucose_fasting", "canonical_name": "Glucose, Fasting", "loinc_code": "1558-6", "category": "chemistry", "canonical_unit": "mg/dL", "plausible_min": 10.0, "plausible_max": 1500.0, "is_trendable": True, "aliases": ["glucose fasting", "fasting glucose", "glu-f", "fasting blood glucose", "fbg", "fbs"]},
    {"id": "glucose", "canonical_name": "Glucose", "loinc_code": "2345-7", "category": "chemistry", "canonical_unit": "mg/dL", "plausible_min": 10.0, "plausible_max": 1500.0, "is_trendable": True, "aliases": ["glucose", "blood glucose", "glu", "sugar", "random blood sugar", "rbs"]},
    {"id": "sodium", "canonical_name": "Sodium", "loinc_code": "2951-2", "category": "chemistry", "canonical_unit": "mmol/L", "plausible_min": 100.0, "plausible_max": 190.0, "is_trendable": True, "aliases": ["sodium", "na", "na+"]},
    {"id": "potassium", "canonical_name": "Potassium", "loinc_code": "2823-3", "category": "chemistry", "canonical_unit": "mmol/L", "plausible_min": 1.0, "plausible_max": 10.0, "is_trendable": True, "aliases": ["potassium", "k", "k+"]},
    {"id": "chloride", "canonical_name": "Chloride", "loinc_code": "2075-0", "category": "chemistry", "canonical_unit": "mmol/L", "plausible_min": 60.0, "plausible_max": 140.0, "is_trendable": True, "aliases": ["chloride", "cl", "cl-"]},
    {"id": "bicarbonate", "canonical_name": "Bicarbonate", "loinc_code": "1963-8", "category": "chemistry", "canonical_unit": "mmol/L", "plausible_min": 5.0, "plausible_max": 50.0, "is_trendable": True, "aliases": ["bicarbonate", "co2", "carbon dioxide", "hco3"]},
    {"id": "calcium", "canonical_name": "Calcium", "loinc_code": "17861-6", "category": "chemistry", "canonical_unit": "mg/dL", "plausible_min": 3.0, "plausible_max": 20.0, "is_trendable": True, "aliases": ["calcium", "ca", "total calcium"]},
    {"id": "magnesium", "canonical_name": "Magnesium", "loinc_code": "2601-3", "category": "chemistry", "canonical_unit": "mg/dL", "plausible_min": 0.3, "plausible_max": 8.0, "is_trendable": True, "aliases": ["magnesium", "mg"]},
    {"id": "phosphorus", "canonical_name": "Phosphorus", "loinc_code": "2777-1", "category": "chemistry", "canonical_unit": "mg/dL", "plausible_min": 0.3, "plausible_max": 15.0, "is_trendable": True, "aliases": ["phosphorus", "phosphate", "po4"]},
    {"id": "uric_acid", "canonical_name": "Uric Acid", "loinc_code": "3084-1", "category": "chemistry", "canonical_unit": "mg/dL", "plausible_min": 0.3, "plausible_max": 25.0, "is_trendable": True, "aliases": ["uric acid", "urate"]},
    {"id": "creatinine", "canonical_name": "Creatinine", "loinc_code": "2160-0", "category": "kidney", "canonical_unit": "mg/dL", "plausible_min": 0.1, "plausible_max": 25.0, "is_trendable": True, "aliases": ["creatinine", "creat", "cr", "serum creatinine"]},
    {"id": "bun", "canonical_name": "Blood Urea Nitrogen", "loinc_code": "3094-0", "category": "kidney", "canonical_unit": "mg/dL", "plausible_min": 1.0, "plausible_max": 250.0, "is_trendable": True, "aliases": ["bun", "blood urea nitrogen", "urea nitrogen", "urea"]},
    {"id": "egfr", "canonical_name": "eGFR", "loinc_code": "33914-3", "category": "kidney", "canonical_unit": "mL/min/1.73m2", "plausible_min": 1.0, "plausible_max": 200.0, "is_trendable": False, "aliases": ["egfr", "estimated gfr", "gfr", "glomerular filtration rate"]},
    {"id": "alt", "canonical_name": "ALT (SGPT)", "loinc_code": "1742-6", "category": "liver", "canonical_unit": "U/L", "plausible_min": 1.0, "plausible_max": 20000.0, "is_trendable": True, "aliases": ["alt", "sgpt", "alanine aminotransferase", "alt sgpt"]},
    {"id": "ast", "canonical_name": "AST (SGOT)", "loinc_code": "1920-8", "category": "liver", "canonical_unit": "U/L", "plausible_min": 1.0, "plausible_max": 20000.0, "is_trendable": True, "aliases": ["ast", "sgot", "aspartate aminotransferase", "ast sgot"]},
    {"id": "alp", "canonical_name": "Alkaline Phosphatase", "loinc_code": "6768-6", "category": "liver", "canonical_unit": "U/L", "plausible_min": 5.0, "plausible_max": 3000.0, "is_trendable": True, "aliases": ["alp", "alkaline phosphatase", "alk phos"]},
    {"id": "bilirubin_total", "canonical_name": "Bilirubin, Total", "loinc_code": "1975-2", "category": "liver", "canonical_unit": "mg/dL", "plausible_min": 0.05, "plausible_max": 60.0, "is_trendable": True, "aliases": ["bilirubin total", "total bilirubin", "tbil", "bilirubin"]},
    {"id": "albumin", "canonical_name": "Albumin", "loinc_code": "1751-7", "category": "liver", "canonical_unit": "g/dL", "plausible_min": 0.5, "plausible_max": 7.0, "is_trendable": True, "aliases": ["albumin", "alb"]},
    {"id": "protein_total", "canonical_name": "Protein, Total", "loinc_code": "2885-2", "category": "liver", "canonical_unit": "g/dL", "plausible_min": 2.0, "plausible_max": 15.0, "is_trendable": True, "aliases": ["protein total", "total protein", "tp"]},
    {"id": "cholesterol_total", "canonical_name": "Cholesterol, Total", "loinc_code": "2093-3", "category": "lipids", "canonical_unit": "mg/dL", "plausible_min": 30.0, "plausible_max": 800.0, "is_trendable": True, "aliases": ["cholesterol total", "total cholesterol", "cholesterol", "chol"]},
    {"id": "hdl", "canonical_name": "HDL Cholesterol", "loinc_code": "2085-9", "category": "lipids", "canonical_unit": "mg/dL", "plausible_min": 5.0, "plausible_max": 200.0, "is_trendable": True, "aliases": ["hdl", "hdl cholesterol", "hdl-c", "high density lipoprotein"]},
    {"id": "ldl", "canonical_name": "LDL Cholesterol", "loinc_code": "13457-7", "category": "lipids", "canonical_unit": "mg/dL", "plausible_min": 5.0, "plausible_max": 600.0, "is_trendable": True, "aliases": ["ldl", "ldl cholesterol", "ldl-c", "ldl calculated", "low density lipoprotein"]},
    {"id": "triglycerides", "canonical_name": "Triglycerides", "loinc_code": "2571-8", "category": "lipids", "canonical_unit": "mg/dL", "plausible_min": 10.0, "plausible_max": 5000.0, "is_trendable": True, "aliases": ["triglycerides", "trig", "tg"]},
    {"id": "hba1c", "canonical_name": "Hemoglobin A1c", "loinc_code": "4548-4", "category": "endocrine", "canonical_unit": "%", "plausible_min": 2.0, "plausible_max": 20.0, "is_trendable": True, "aliases": ["hba1c", "hemoglobin a1c", "haemoglobin a1c", "a1c", "glycohemoglobin", "hb a1c", "ghb"]},
    {"id": "tsh", "canonical_name": "TSH", "loinc_code": "3016-3", "category": "endocrine", "canonical_unit": "mIU/L", "plausible_min": 0.001, "plausible_max": 500.0, "is_trendable": True, "aliases": ["tsh", "thyroid stimulating hormone", "thyrotropin"]},
    {"id": "free_t4", "canonical_name": "Free T4", "loinc_code": "3024-7", "category": "endocrine", "canonical_unit": "ng/dL", "plausible_min": 0.05, "plausible_max": 12.0, "is_trendable": True, "aliases": ["free t4", "t4 free", "ft4", "free thyroxine"]},
    {"id": "vitamin_d", "canonical_name": "Vitamin D, 25-Hydroxy", "loinc_code": "1989-3", "category": "endocrine", "canonical_unit": "ng/mL", "plausible_min": 1.0, "plausible_max": 200.0, "is_trendable": True, "aliases": ["vitamin d", "25-hydroxyvitamin d", "25-oh vitamin d", "vit d", "vitamin d 25 hydroxy"]},
    {"id": "vitamin_b12", "canonical_name": "Vitamin B12", "loinc_code": "2132-9", "category": "endocrine", "canonical_unit": "pg/mL", "plausible_min": 20.0, "plausible_max": 5000.0, "is_trendable": True, "aliases": ["vitamin b12", "b12", "cobalamin"]},
    {"id": "ferritin", "canonical_name": "Ferritin", "loinc_code": "2276-4", "category": "hematology", "canonical_unit": "ng/mL", "plausible_min": 1.0, "plausible_max": 20000.0, "is_trendable": True, "aliases": ["ferritin"]},
    {"id": "crp", "canonical_name": "C-Reactive Protein", "loinc_code": "1988-5", "category": "other", "canonical_unit": "mg/L", "plausible_min": 0.01, "plausible_max": 600.0, "is_trendable": True, "aliases": ["crp", "c-reactive protein", "c reactive protein"]},
    {"id": "esr", "canonical_name": "Erythrocyte Sedimentation Rate", "loinc_code": "30341-2", "category": "other", "canonical_unit": "mm/h", "plausible_min": 0.0, "plausible_max": 200.0, "is_trendable": True, "aliases": ["esr", "sed rate", "erythrocyte sedimentation rate"]},
]


def seed_health_parameters(db: Session) -> None:
    """Idempotently seed canonical health parameters into PostgreSQL."""
    existing_ids = {
        row[0] for row in db.query(HealthParameter.id).all()
    }
    added = False
    for item in SEED_HEALTH_PARAMETERS:
        if item["id"] not in existing_ids:
            db.add(HealthParameter(**item))
            added = True
    if added:
        db.commit()
