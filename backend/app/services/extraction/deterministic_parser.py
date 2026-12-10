from dataclasses import dataclass
import re
from app.services.validation.validator import RawExtractedItem


@dataclass
class ExtractedMetadata:
    patient_name: str | None = None
    lab_name: str | None = None
    report_date_raw: str | None = None
    report_type: str | None = None


_LAB_ROW_PATTERNS = [
    # "Hemoglobin: 12.4 g/dL (12.0-16.0) H" or "Hemoglobin   12.4   g/dL   12.0 - 16.0   [H]"
    re.compile(
        r"^(?P<name>[A-Za-z][A-Za-z0-9 ,\-/()+]{1,60}?)"
        r"(?:\s*[:=]\s*|\s{2,})"
        r"(?P<val>[<>≤≥]?\s*-?\d+(?:\.\d+)?)"
        r"(?:\s+(?P<unit>[A-Za-z%/*^0-9µμ]+(?:/[A-Za-z0-9*µμ^]+)*))?"
        r"(?:\s+[\(\[\{]?(?:ref(?:erence)?(?:\s*range)?\s*[:=]?\s*)?"
        r"(?P<ref>\d+(?:\.\d+)?\s*[-–to]+\s*\d+(?:\.\d+)?)[\)\]\}]?)?"
        r"(?:\s+\[?(?P<flag>HH|LL|H|L|HIGH|LOW|NORMAL|ABNORMAL|A)\]?)?"
        r"\s*$",
        re.IGNORECASE,
    ),
]

_MED_LINE_RE = re.compile(
    r"^(?:Rx|Medication|Tab\.?|Cap\.?|Syrup|Inj\.?)\s*[:\-]?\s*(?P<name>[A-Za-z][A-Za-z0-9 \-+/]{2,60}?)"
    r"(?:\s+(?P<dose>\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|IU|units?)(?:\s+[^,;]{0,40})?))?$",
    re.IGNORECASE,
)


def parse_document_metadata_deterministic(pages_text: list[str]) -> ExtractedMetadata:
    meta = ExtractedMetadata()
    joined = "\n".join(pages_text)

    m_patient = re.search(
        r"(?:Patient\s*Name|Patient|Name)\s*[:\-]\s*([A-Za-z][A-Za-z .,'\-]{2,80})",
        joined,
        re.IGNORECASE,
    )
    if m_patient:
        meta.patient_name = m_patient.group(1).strip().split("  ")[0]

    m_lab = re.search(
        r"(?:Laboratory|Lab\s*Name|Facility|Hospital|Clinic|Diagnostics)\s*[:\-]\s*([A-Za-z0-9][A-Za-z0-9 .,'&\-]{2,100})",
        joined,
        re.IGNORECASE,
    )
    if m_lab:
        meta.lab_name = m_lab.group(1).strip()

    m_date = re.search(
        r"(?:Report\s*Date|Collection\s*Date|Test\s*Date|Sample\s*Date|Date)\s*[:\-]\s*"
        r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4})",
        joined,
        re.IGNORECASE,
    )
    if m_date:
        meta.report_date_raw = m_date.group(1).strip()

    return meta


def extract_page_items_deterministic(page_number: int, page_text: str) -> list[RawExtractedItem]:
    """Deterministically parse structured lab rows and prescriptions from page lines."""
    items: list[RawExtractedItem] = []
    if not page_text.strip():
        return items

    skip_prefixes = {
        "patient", "patient name", "name", "age", "sex", "gender", "dob", "date",
        "report date", "collection date", "page", "phone", "address", "doctor",
        "physician", "lab", "laboratory", "id", "mrn", "uhid", "ref by",
    }

    for raw_line in page_text.splitlines():
        line = raw_line.strip()
        if len(line) < 5 or len(line) > 220:
            continue

        # Medication lines
        m_med = _MED_LINE_RE.match(line)
        if m_med:
            med_name = m_med.group("name").strip()
            dose = (m_med.group("dose") or "").strip() or None
            items.append(
                RawExtractedItem(
                    record_type="medication",
                    parameter_name_raw=med_name,
                    value_raw=dose or "Prescribed",
                    page_number=page_number,
                    source_quote=line,
                )
            )
            continue

        # Lab rows
        for pattern in _LAB_ROW_PATTERNS:
            m = pattern.match(line)
            if not m:
                continue
            name = m.group("name").strip()
            if name.lower() in skip_prefixes:
                break
            # Ignore obvious date/phone false matches
            if re.search(r"\b(phone|tel|fax|pin|zip|age|year|id|mrn)\b", name, re.IGNORECASE):
                break

            val = m.group("val").strip()
            unit = m.group("unit").strip() if m.group("unit") else None
            # Prevent picking up reference keywords like "Ref" as unit
            if unit and unit.lower() in {"ref", "reference", "range", "normal", "high", "low"}:
                unit = None
            ref_raw = m.group("ref").strip() if m.group("ref") else None
            flag = m.group("flag").upper() if m.group("flag") else None

            items.append(
                RawExtractedItem(
                    record_type="lab_result",
                    parameter_name_raw=name,
                    value_raw=val,
                    unit_raw=unit,
                    ref_range_raw=ref_raw,
                    abnormal_flag=flag,
                    page_number=page_number,
                    source_quote=line,
                )
            )
            break

    return items
