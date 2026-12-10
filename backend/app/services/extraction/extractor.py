from dataclasses import dataclass
from app.services.extraction.deterministic_parser import (
    ExtractedMetadata,
    extract_page_items_deterministic,
    parse_document_metadata_deterministic,
)
from app.services.extraction.llm_client import LLMClient, LLMUnavailableError
from app.services.validation.validator import RawExtractedItem

EXTRACTION_SYSTEM_PROMPT = """You are a medical document information extraction assistant.
Extract ONLY facts explicitly stated in the provided medical report page text.
Return a JSON object with:
{
  "metadata": {
    "patient_name": string | null,
    "lab_name": string | null,
    "report_date": string | null,
    "report_type": string | null
  },
  "items": [
    {
      "record_type": "lab_result" | "medication" | "condition" | "allergy" | "procedure" | "follow_up",
      "parameter_name_raw": string,
      "value_raw": string | number | null,
      "unit_raw": string | null,
      "ref_range_raw": string | null,
      "abnormal_flag": string | null,
      "report_date_raw": string | null,
      "source_quote": string
    }
  ]
}
CRITICAL RULES:
- Every item MUST include an exact verbatim substring "source_quote" copied directly from the page text.
- Never invent values, units, or reference ranges not present in the page text.
- Do not interpret or diagnose."""


@dataclass
class ExtractionBatchResult:
    metadata: ExtractedMetadata
    items: list[RawExtractedItem]
    used_llm: bool
    warnings: list[str]


async def extract_structured_from_pages(
    pages: list[tuple[int, str]],
    *,
    allow_llm: bool = True,
) -> ExtractionBatchResult:
    """
    Extract metadata and medical items using deterministic line parsing first,
    optionally enriched by the configured LLM when available.
    """
    warnings: list[str] = []
    texts = [text for _, text in pages if text.strip()]
    meta = parse_document_metadata_deterministic(texts)

    merged_items: list[RawExtractedItem] = []
    seen_keys: set[tuple[int, str, str]] = set()

    def _add_item(item: RawExtractedItem) -> None:
        key = (
            item.page_number,
            item.record_type.lower(),
            item.parameter_name_raw.strip().lower(),
        )
        if key not in seen_keys and item.parameter_name_raw.strip():
            seen_keys.add(key)
            merged_items.append(item)

    # 1. Always run deterministic extraction first (fast, zero-hallucination baseline)
    for page_no, page_text in pages:
        for det_item in extract_page_items_deterministic(page_no, page_text):
            _add_item(det_item)

    # 2. Optionally run configured LLM for complex prose / unstructured prescriptions
    used_llm = False
    if allow_llm and texts:
        llm = LLMClient()
        for page_no, page_text in pages:
            if not page_text.strip():
                continue
            try:
                resp = await llm.complete_json(
                    system_prompt=EXTRACTION_SYSTEM_PROMPT,
                    user_prompt=f"PAGE {page_no} TEXT:\n{page_text[:6000]}",
                )
                used_llm = True
                m = resp.get("metadata") or {}
                if isinstance(m, dict):
                    meta.patient_name = meta.patient_name or m.get("patient_name")
                    meta.lab_name = meta.lab_name or m.get("lab_name")
                    meta.report_date_raw = meta.report_date_raw or m.get("report_date")
                    meta.report_type = meta.report_type or m.get("report_type")

                for raw in resp.get("items") or []:
                    if not isinstance(raw, dict):
                        continue
                    _add_item(
                        RawExtractedItem(
                            record_type=str(raw.get("record_type") or "lab_result"),
                            parameter_name_raw=str(raw.get("parameter_name_raw") or "").strip(),
                            value_raw=raw.get("value_raw"),
                            unit_raw=raw.get("unit_raw"),
                            ref_range_raw=raw.get("ref_range_raw"),
                            abnormal_flag=raw.get("abnormal_flag"),
                            report_date_raw=raw.get("report_date_raw"),
                            page_number=page_no,
                            source_quote=str(raw.get("source_quote") or ""),
                        )
                    )
            except LLMUnavailableError as exc:
                warnings.append(f"LLM skipped on page {page_no}: {exc}; used deterministic parser.")
                break
            except Exception as exc:
                warnings.append(f"LLM extraction error on page {page_no}: {exc}; kept deterministic parser.")

    return ExtractionBatchResult(
        metadata=meta,
        items=merged_items,
        used_llm=used_llm,
        warnings=warnings,
    )
