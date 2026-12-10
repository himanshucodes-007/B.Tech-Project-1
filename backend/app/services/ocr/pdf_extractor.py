from dataclasses import dataclass
from pathlib import Path
import pymupdf

from app.services.ocr.image_preproc import preprocess_for_ocr
from app.services.ocr.tesseract_ocr import TesseractUnavailableError, run_tesseract_ocr


@dataclass
class ExtractedPageContent:
    page_number: int
    native_text: str | None
    ocr_text: str | None
    combined_text: str
    extraction_method: str  # native_pdf | ocr | hybrid | ocr_unavailable
    ocr_confidence: float | None
    warning: str | None = None


def _is_usable_text_layer(text: str | None) -> bool:
    """Assess whether PyMuPDF extracted text is usable prose/tables vs. an empty/garbled scan."""
    if not text:
        return False
    stripped = text.strip()
    if len(stripped) < 30:
        return False
    alnum = sum(1 for c in stripped if c.isalnum())
    bad = stripped.count("\ufffd")
    if alnum < 15 or bad / max(1, len(stripped)) > 0.05:
        return False
    return True


def _reconstruct_pdf_page_lines(page: pymupdf.Page) -> str:
    """Reconstruct lines and column tabs from PyMuPDF word bounding boxes."""
    words = page.get_text("words")  # (x0, y0, x1, y1, word, block_no, line_no, word_no)
    if not words:
        return page.get_text("text").strip()

    # Sort top-to-bottom then left-to-right, clustering words with close Y baselines.
    words_sorted = sorted(words, key=lambda w: (round(w[1] / 4.0), w[0]))
    lines: list[list[tuple]] = []
    for w in words_sorted:
        if not lines:
            lines.append([w])
            continue
        prev_y = lines[-1][0][1]
        if abs(w[1] - prev_y) <= 4.5:
            lines[-1].append(w)
        else:
            lines.append([w])

    rendered_lines: list[str] = []
    for line_words in lines:
        line_words.sort(key=lambda w: w[0])
        parts: list[str] = []
        for idx, w in enumerate(line_words):
            if idx > 0:
                gap = w[0] - line_words[idx - 1][2]
                # Preserve large column gaps as spaces/tabs so table columns stay distinct.
                parts.append("   " if gap > 18 else " ")
            parts.append(str(w[4]))
        line_str = "".join(parts).strip()
        if line_str:
            rendered_lines.append(line_str)
    return "\n".join(rendered_lines)


def extract_document_pages(storage_path: str, mime_type: str) -> list[ExtractedPageContent]:
    """Extract text per page from digital PDFs, scanned PDFs, or uploaded images."""
    path = Path(storage_path)
    if not path.exists():
        raise FileNotFoundError(f"Stored file not found: {storage_path}")

    raw_bytes = path.read_bytes()
    results: list[ExtractedPageContent] = []

    if mime_type == "application/pdf":
        with pymupdf.open(stream=raw_bytes, filetype="pdf") as pdf:
            for page_idx, page in enumerate(pdf, start=1):
                native = _reconstruct_pdf_page_lines(page)
                if _is_usable_text_layer(native):
                    results.append(
                        ExtractedPageContent(
                            page_number=page_idx,
                            native_text=native,
                            ocr_text=None,
                            combined_text=native,
                            extraction_method="native_pdf",
                            ocr_confidence=1.0,
                        )
                    )
                else:
                    # Scanned or low-quality PDF page: rasterize at ~250 DPI -> OpenCV -> Tesseract
                    pix = page.get_pixmap(dpi=250, alpha=False)
                    png_bytes = pix.tobytes("png")
                    preproc_bytes = preprocess_for_ocr(png_bytes)
                    try:
                        ocr_res = run_tesseract_ocr(preproc_bytes)
                        combined = "\n".join(
                            part for part in (native.strip(), ocr_res.text.strip()) if part
                        )
                        results.append(
                            ExtractedPageContent(
                                page_number=page_idx,
                                native_text=native or None,
                                ocr_text=ocr_res.text or None,
                                combined_text=combined,
                                extraction_method="hybrid" if native.strip() else "ocr",
                                ocr_confidence=ocr_res.confidence,
                            )
                        )
                    except TesseractUnavailableError as exc:
                        results.append(
                            ExtractedPageContent(
                                page_number=page_idx,
                                native_text=native or None,
                                ocr_text=None,
                                combined_text=native.strip(),
                                extraction_method="ocr_unavailable",
                                ocr_confidence=None,
                                warning=str(exc),
                            )
                        )
    else:
        preproc_bytes = preprocess_for_ocr(raw_bytes)
        try:
            ocr_res = run_tesseract_ocr(preproc_bytes)
            results.append(
                ExtractedPageContent(
                    page_number=1,
                    native_text=None,
                    ocr_text=ocr_res.text or None,
                    combined_text=ocr_res.text,
                    extraction_method="ocr",
                    ocr_confidence=ocr_res.confidence,
                )
            )
        except TesseractUnavailableError as exc:
            results.append(
                ExtractedPageContent(
                    page_number=1,
                    native_text=None,
                    ocr_text=None,
                    combined_text="",
                    extraction_method="ocr_unavailable",
                    ocr_confidence=None,
                    warning=str(exc),
                )
            )

    return results
