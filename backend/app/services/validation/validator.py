from dataclasses import dataclass, field
from datetime import date
import re
from typing import Iterable

from app.services.validation.dates import check_date_sanity, parse_date
from app.services.validation.quote_gate import QuoteCheck, check_quote
from app.services.validation.units import convert_to_canonical, resolve_parameter


@dataclass
class RawExtractedItem:
    record_type: str  # lab_result | medication | condition | allergy | procedure | follow_up
    parameter_name_raw: str
    value_raw: str | float | int | None = None
    unit_raw: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    ref_range_raw: str | None = None
    abnormal_flag: str | None = None
    report_date_raw: str | None = None
    page_number: int = 1
    source_quote: str = ""


@dataclass
class ParsedValue:
    numeric: float | None
    text: str | None
    comparator: str | None
    trailing_unit: str | None


@dataclass
class ReviewFlag:
    reason_code: str
    severity: str
    details: str


@dataclass
class ValidatedRecord:
    record_type: str
    parameter_id: str | None
    parameter_name_raw: str
    value_numeric: float | None
    value_text: str | None
    comparator: str | None
    unit_raw: str | None
    value_canonical: float | None
    unit_canonical: str | None
    ref_low: float | None
    ref_high: float | None
    ref_range_raw: str | None
    abnormal_flag: str | None
    report_date: date | None
    page_number: int
    source_quote: str
    quote_match_type: str
    confidence_score: float
    verification_status: str  # verified | pending_review
    flags: list[ReviewFlag] = field(default_factory=list)


def parse_value(raw: str | float | int | None) -> ParsedValue:
    if raw is None or raw == "":
        return ParsedValue(numeric=None, text=None, comparator=None, trailing_unit=None)
    if isinstance(raw, (int, float)):
        return ParsedValue(numeric=float(raw), text=None, comparator=None, trailing_unit=None)

    s = str(raw).strip()
    m = re.match(r"^([<>≤≥])?\s*(-?\d+(?:[.,]\d+)?)\s*(.*)$", s)
    if m:
        rest = (m.group(3) or "").strip()
        if not re.search(r"\d", rest):
            cmp_raw = m.group(1)
            cmp_norm = "<" if cmp_raw in {"<", "≤"} else (">" if cmp_raw in {">", "≥"} else None)
            num_val = float(m.group(2).replace(",", "."))
            return ParsedValue(
                numeric=num_val,
                text=None,
                comparator=cmp_norm,
                trailing_unit=rest or None,
            )
    return ParsedValue(numeric=None, text=s, comparator=None, trailing_unit=None)


def parse_ref_range(ref_range_raw: str | None) -> tuple[float | None, float | None]:
    if not ref_range_raw:
        return None, None
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*[-–to]+\s*(-?\d+(?:\.\d+)?)", ref_range_raw)
    if not m:
        return None, None
    lo, hi = float(m.group(1)), float(m.group(2))
    return (lo, hi) if hi > lo else (None, None)


def compare_patient_name(doc_name: str | None, account_name: str | None) -> bool | None:
    """Return True if compatible, False on genuine mismatch, None if unavailable."""
    if not doc_name or not account_name:
        return None
    norm = lambda s: [t for t in re.sub(r"[^a-z\s]", " ", s.lower()).split() if len(t) > 1]
    d_tokens = set(norm(doc_name))
    a_tokens = set(norm(account_name))
    if not d_tokens or not a_tokens:
        return None
    overlap = d_tokens.intersection(a_tokens)
    return len(overlap) >= 1


def validate_extracted_item(
    item: RawExtractedItem,
    *,
    page_sources: list[str | None],
    parameters: Iterable,
    fallback_date: date | None = None,
    birth_date: date | None = None,
    date_convention: str | None = None,
    ocr_confidence: float | None = None,
) -> ValidatedRecord:
    """Validate an extracted medical item through Quote Gate + deterministic medical rules."""
    flags: list[ReviewFlag] = []

    # 1. Quote Gate verification
    quote_res: QuoteCheck = (
        check_quote(item.source_quote, page_sources)
        if item.source_quote.strip()
        else QuoteCheck(verdict="not_found", missing_numbers=[], passed=False)
    )
    if not quote_res.passed:
        detail = "Supporting verbatim quote not found on source page."
        if quote_res.missing_numbers:
            detail += f" Missing numeric tokens: {', '.join(quote_res.missing_numbers)}."
        flags.append(ReviewFlag("quote_not_found", "high", detail))

    # 2. Value parsing
    parsed = parse_value(item.value_raw)
    effective_unit = (item.unit_raw or parsed.trailing_unit or "").strip() or None

    # 3. Parameter resolution & unit checks (for lab results)
    matched_param = None
    resolution_method = "n/a"
    value_canonical: float | None = None
    unit_canonical: str | None = None

    if item.record_type == "lab_result":
        matched_param, resolution_method = resolve_parameter(item.parameter_name_raw, parameters)
        if matched_param is None:
            flags.append(
                ReviewFlag(
                    "unmapped_parameter",
                    "low",
                    f"Parameter '{item.parameter_name_raw}' did not match canonical dictionary.",
                )
            )

        if parsed.numeric is not None and not effective_unit:
            flags.append(
                ReviewFlag(
                    "missing_unit",
                    "medium",
                    f"Numeric measurement for '{item.parameter_name_raw}' has no unit.",
                )
            )

        if parsed.numeric is not None and matched_param is not None and effective_unit:
            conv = convert_to_canonical(
                parsed.numeric,
                effective_unit,
                matched_param.id,
                matched_param.canonical_unit,
            )
            if conv:
                value_canonical = conv.value
                unit_canonical = conv.unit
            else:
                flags.append(
                    ReviewFlag(
                        "unit_unknown",
                        "medium",
                        f"Unit '{effective_unit}' could not be converted to canonical '{matched_param.canonical_unit}'.",
                    )
                )

        # Physiological plausibility check
        check_val = value_canonical if value_canonical is not None else parsed.numeric
        if matched_param is not None and check_val is not None:
            if (
                matched_param.plausible_min is not None and check_val < matched_param.plausible_min
            ) or (
                matched_param.plausible_max is not None and check_val > matched_param.plausible_max
            ):
                flags.append(
                    ReviewFlag(
                        "implausible_value",
                        "high",
                        f"Value {check_val} outside plausible bounds ({matched_param.plausible_min}..{matched_param.plausible_max}).",
                    )
                )

    # 4. Reference range & abnormal flag consistency check
    ref_low, ref_high = item.ref_low, item.ref_high
    if (ref_low is None or ref_high is None) and item.ref_range_raw:
        ref_low, ref_high = parse_ref_range(item.ref_range_raw)

    flag_norm = (item.abnormal_flag or "").strip().upper()
    if (
        item.record_type == "lab_result"
        and parsed.numeric is not None
        and not parsed.comparator
        and ref_low is not None
        and ref_high is not None
        and ref_high > ref_low
    ):
        out_of_range = parsed.numeric < ref_low or parsed.numeric > ref_high
        flag_says_abnormal = flag_norm in {"H", "L", "HH", "LL", "HIGH", "LOW"}
        if out_of_range and not flag_norm:
            flags.append(
                ReviewFlag(
                    "flag_range_mismatch",
                    "medium",
                    f"Value {parsed.numeric} is outside printed range {ref_low}-{ref_high} with no abnormal flag.",
                )
            )
        elif not out_of_range and flag_says_abnormal:
            flags.append(
                ReviewFlag(
                    "flag_range_mismatch",
                    "medium",
                    f"Value {parsed.numeric} is inside range {ref_low}-{ref_high} but flagged '{flag_norm}'.",
                )
            )

    # 5. Date parsing & sanity
    resolved_date: date | None = fallback_date
    if item.report_date_raw:
        pd = parse_date(item.report_date_raw, convention=date_convention)
        if pd.iso_date:
            sane, reason = check_date_sanity(pd.iso_date, birth_date=birth_date)
            if sane:
                resolved_date = pd.iso_date
            else:
                flags.append(
                    ReviewFlag(
                        "date_out_of_range",
                        "high",
                        f"Extracted date {pd.iso_date} failed sanity check ({reason}).",
                    )
                )
        else:
            flags.append(
                ReviewFlag(
                    "date_convention_unknown"
                    if pd.reason == "ambiguous_no_convention"
                    else "date_out_of_range",
                    "medium",
                    f"Could not reliably parse date '{item.report_date_raw}'.",
                )
            )

    # 6. OCR confidence check
    if ocr_confidence is not None and ocr_confidence < 0.65:
        flags.append(
            ReviewFlag(
                "low_ocr_quality",
                "medium",
                f"Page OCR confidence was low ({ocr_confidence:.2f}); verify digits against source image.",
            )
        )

    # Deterministic confidence calculation (never trusts an LLM self-score)
    confidence = 0.95 if quote_res.verdict == "exact" else (0.75 if quote_res.verdict == "fuzzy" else 0.15)
    if resolution_method == "unmapped" and item.record_type == "lab_result":
        confidence *= 0.85
    if ocr_confidence is not None and ocr_confidence < 0.8:
        confidence *= max(0.5, ocr_confidence)
    confidence = round(confidence, 3)

    # Only mark verified when Quote Gate passes AND there are zero blocking/uncertain flags
    blocking_reasons = {
        "quote_not_found",
        "implausible_value",
        "unit_unknown",
        "missing_unit",
        "flag_range_mismatch",
        "date_out_of_range",
        "date_convention_unknown",
        "low_ocr_quality",
    }
    has_blocking = any(f.reason_code in blocking_reasons for f in flags)
    status = "verified" if quote_res.passed and not has_blocking else "pending_review"

    return ValidatedRecord(
        record_type=item.record_type,
        parameter_id=matched_param.id if matched_param else None,
        parameter_name_raw=item.parameter_name_raw.strip(),
        value_numeric=parsed.numeric,
        value_text=parsed.text,
        comparator=parsed.comparator,
        unit_raw=effective_unit,
        value_canonical=value_canonical,
        unit_canonical=unit_canonical,
        ref_low=ref_low,
        ref_high=ref_high,
        ref_range_raw=item.ref_range_raw,
        abnormal_flag=flag_norm or None,
        report_date=resolved_date,
        page_number=item.page_number,
        source_quote=item.source_quote.strip(),
        quote_match_type=quote_res.verdict,
        confidence_score=confidence,
        verification_status=status,
        flags=flags,
    )
