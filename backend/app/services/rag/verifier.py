from dataclasses import dataclass, field
import re

from app.services.validation.quote_gate import numeric_tokens
from app.services.validation.units import normalize_unit

_CITATION_TAG_RE = re.compile(r"\[(\d{1,2})\]")
_UNIT_TOKEN_RE = re.compile(
    r"\b(?:mg/dl|g/dl|mmol/l|umol/l|nmol/l|pmol/l|ng/ml|ng/dl|pg/ml|"
    r"miu/l|uiu/ml|iu/l|u/l|meq/l|mm/h|fl|mg/l|g/l|k/ul|m/ul|cells/ul|"
    r"10\*3/ul|10\*6/ul|10\*9/l|10\*12/l)\b|%",
    re.IGNORECASE,
)


@dataclass
class VerificationResult:
    passed: bool
    status: str  # verified_grounded | unverified_withheld
    invalid_citations: list[int] = field(default_factory=list)
    unverified_numbers: list[str] = field(default_factory=list)
    unverified_units: list[str] = field(default_factory=list)
    uncited_numeric_sentences: list[str] = field(default_factory=list)
    used_citation_indices: list[int] = field(default_factory=list)
    reason: str | None = None


def _split_sentences(text: str) -> list[str]:
    # Split on sentence punctuation or newlines while preserving decimals like 12.4
    parts = re.split(r"(?<!\d)[.!?](?:\s+|$)|\n+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _source_blob_for_citation(source: dict) -> str:
    parts = [
        str(source.get("raw_text") or ""),
        str(source.get("report_date") or ""),
        str(source.get("document_title") or ""),
        f"page {source.get('page_number', '')}",
    ]
    return " ".join(parts)


def _strip_leading_list_number(sentence: str) -> str:
    return re.sub(r"^\s*\d+[.)]\s+", "", sentence)


def verify_grounded_answer(answer: str, sources: list[dict]) -> VerificationResult:
    """
    Strictly verify that an LLM-generated response:
    1. Only cites valid source indices [1..len(sources)].
    2. Never cites a number absent from the specific cited source(s) (prevents cross-chunk misattribution).
    3. Never introduces a clinical measurement unit absent from the cited source(s).
    4. Does not state clinical numbers in sentences with no citation at all.
    """
    if not answer or not answer.strip():
        return VerificationResult(
            passed=False,
            status="unverified_withheld",
            reason="Empty answer generated.",
        )

    max_idx = len(sources)
    all_tags = [int(m.group(1)) for m in _CITATION_TAG_RE.finditer(answer)]
    invalid_citations = sorted({idx for idx in all_tags if idx < 1 or idx > max_idx})
    used_valid = sorted({idx for idx in all_tags if 1 <= idx <= max_idx})

    if invalid_citations:
        return VerificationResult(
            passed=False,
            status="unverified_withheld",
            invalid_citations=invalid_citations,
            used_citation_indices=used_valid,
            reason=f"Answer referenced nonexistent citation(s): {invalid_citations}.",
        )

    source_num_sets: dict[int, set[str]] = {}
    source_unit_sets: dict[int, set[str]] = {}
    for idx, src in enumerate(sources, start=1):
        blob = _source_blob_for_citation(src)
        source_num_sets[idx] = {n.replace(" ", "").lower() for n in numeric_tokens(blob)}
        source_unit_sets[idx] = {normalize_unit(m.group(0)) for m in _UNIT_TOKEN_RE.finditer(blob)}

    unverified_numbers: list[str] = []
    unverified_units: list[str] = []
    uncited_numeric_sentences: list[str] = []

    sentences = _split_sentences(answer)
    for sent in sentences:
        sent_tags = [int(m.group(1)) for m in _CITATION_TAG_RE.finditer(sent) if 1 <= int(m.group(1)) <= max_idx]
        cleaned_sent = _strip_leading_list_number(_CITATION_TAG_RE.sub(" ", sent))
        sent_nums = [n.replace(" ", "").lower() for n in numeric_tokens(cleaned_sent)]
        sent_units = [normalize_unit(m.group(0)) for m in _UNIT_TOKEN_RE.finditer(cleaned_sent)]

        if not sent_nums and not sent_units:
            continue

        if not sent_tags:
            # If the sentence contains clinical numbers/units and lacks its own [n] citation,
            # flag it unless there are no citations anywhere (caught below).
            uncited_numeric_sentences.append(sent)
            allowed_nums = set().union(*source_num_sets.values()) if source_num_sets else set()
            allowed_units = set().union(*source_unit_sets.values()) if source_unit_sets else set()
        else:
            allowed_nums = set().union(*(source_num_sets[i] for i in sent_tags))
            allowed_units = set().union(*(source_unit_sets[i] for i in sent_tags))

        for num in sent_nums:
            # Normalize trailing zeros on decimals for fair comparison (12.40 vs 12.4)
            num_variants = {num}
            try:
                stripped_num = num.lstrip("<>≤≥")
                prefix = num[: len(num) - len(stripped_num)]
                if "." in stripped_num:
                    num_variants.add(prefix + stripped_num.rstrip("0").rstrip("."))
            except Exception:
                pass
            if not any(v in allowed_nums for v in num_variants):
                unverified_numbers.append(num)

        for unit in sent_units:
            if unit not in allowed_units:
                unverified_units.append(unit)

    if unverified_numbers or unverified_units or uncited_numeric_sentences:
        reasons = []
        if unverified_numbers:
            reasons.append(f"unverified numbers {unverified_numbers}")
        if unverified_units:
            reasons.append(f"unverified units {unverified_units}")
        if uncited_numeric_sentences:
            reasons.append("numeric claim(s) missing inline [n] citation")
        return VerificationResult(
            passed=False,
            status="unverified_withheld",
            unverified_numbers=unverified_numbers,
            unverified_units=unverified_units,
            uncited_numeric_sentences=uncited_numeric_sentences,
            used_citation_indices=used_valid,
            reason="Verification failed: " + "; ".join(reasons) + ".",
        )

    return VerificationResult(
        passed=True,
        status="verified_grounded",
        used_citation_indices=used_valid,
    )
