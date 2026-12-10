from dataclasses import dataclass
import re

_SECTION_RE = re.compile(
    r"^(?:"
    r"ALLERGIES|MEDICATIONS?|CURRENT MEDICATIONS?|PRESCRIPTIONS?|"
    r"DIAGNOS(?:IS|ES)|ASSESSMENT|IMPRESSION|CLINICAL SUMMARY|"
    r"LABORATORY RESULTS?|LAB RESULTS?|HEMATOLOGY|BIOCHEMISTRY|CHEMISTRY|LIPID PANEL|"
    r"KIDNEY FUNCTION|LIVER FUNCTION|THYROID|ENDOCRINE|VITALS?|VITAL SIGNS|"
    r"PROCEDURES?|HISTORY|PAST MEDICAL HISTORY|FOLLOW[- ]?UP|RECOMMENDATIONS?|PLAN"
    r")\b[:\-]?\s*$",
    re.IGNORECASE,
)


@dataclass
class ChunkDraft:
    page_number: int
    chunk_index: int
    section_label: str | None
    raw_text: str
    embedded_text: str
    token_count: int


def _detect_section(line: str) -> str | None:
    s = line.strip()
    if len(s) > 64:
        return None
    if _SECTION_RE.match(s):
        return s.rstrip(":- ").title()
    if s.endswith(":") and len(s.split()) <= 4 and s[:-1].replace(" ", "").isalpha():
        return s[:-1].title()
    return None


def chunk_document_pages(
    pages: list[tuple[int, str]],
    *,
    document_title: str,
    category: str,
    report_date_str: str | None = None,
    max_words: int = 200,
    overlap_lines: int = 2,
) -> list[ChunkDraft]:
    """
    Split document pages into retrieval chunks strictly respecting page boundaries
    and never breaking mid-line or mid-table-row.
    """
    chunks: list[ChunkDraft] = []
    global_idx = 0

    for page_no, text in pages:
        if not text or not text.strip():
            continue

        lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue

        current_section: str | None = None
        buf_lines: list[str] = []
        buf_words = 0

        def _flush(section_for_chunk: str | None) -> None:
            nonlocal global_idx
            if not buf_lines:
                return
            raw_text = "\n".join(buf_lines).strip()
            if not raw_text:
                return
            header_parts = [
                report_date_str or "undated",
                category.replace("_", " "),
                document_title,
                section_for_chunk or "General",
                f"Page {page_no}",
            ]
            header = f"[{' | '.join(header_parts)}]"
            embedded_text = f"{header}\n{raw_text}"
            word_cnt = len(raw_text.split())
            chunks.append(
                ChunkDraft(
                    page_number=page_no,
                    chunk_index=global_idx,
                    section_label=section_for_chunk,
                    raw_text=raw_text,
                    embedded_text=embedded_text,
                    token_count=word_cnt,
                )
            )
            global_idx += 1

        for ln in lines:
            detected = _detect_section(ln)
            ln_words = len(ln.split())

            # Flush before starting a new major section if buffer already has content
            if detected and buf_lines and buf_words >= 40:
                _flush(current_section)
                buf_lines = []
                buf_words = 0

            if detected:
                current_section = detected

            if buf_lines and (buf_words + ln_words > max_words):
                _flush(current_section)
                tail = buf_lines[-overlap_lines:] if overlap_lines > 0 else []
                buf_lines = list(tail)
                buf_words = sum(len(x.split()) for x in buf_lines)

            buf_lines.append(ln)
            buf_words += ln_words

        _flush(current_section)

    return chunks
