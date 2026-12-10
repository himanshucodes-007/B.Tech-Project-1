from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import shutil
from PIL import Image
import pytesseract
from pytesseract import Output

from app.core.config import get_settings


class TesseractUnavailableError(RuntimeError):
    """Raised when Tesseract OCR binary is not installed or configured."""


@dataclass
class OcrPageResult:
    text: str
    confidence: float


def resolve_tesseract_cmd() -> str | None:
    settings = get_settings()
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).exists():
        return settings.tesseract_cmd
    which_path = shutil.which("tesseract")
    if which_path:
        return which_path
    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if Path(candidate).exists():
            return candidate
    return None


def run_tesseract_ocr(image_bytes: bytes) -> OcrPageResult:
    """Run Tesseract OCR on preprocessed image bytes and compute mean word confidence."""
    cmd = resolve_tesseract_cmd()
    if not cmd:
        raise TesseractUnavailableError(
            "Tesseract OCR binary not found. Install Tesseract OCR or set TESSERACT_CMD in .env."
        )

    pytesseract.pytesseract.tesseract_cmd = cmd
    with Image.open(BytesIO(image_bytes)) as img:
        data = pytesseract.image_to_data(
            img,
            config="--oem 3 --psm 6",
            output_type=Output.DICT,
        )

    # Reconstruct lines preserving word spacing and line breaks.
    lines: dict[tuple[int, int, int], list[str]] = {}
    confs: list[float] = []

    n = len(data.get("text", []))
    for i in range(n):
        word = (data["text"][i] or "").strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if word:
            key = (
                int(data["block_num"][i]),
                int(data["par_num"][i]),
                int(data["line_num"][i]),
            )
            lines.setdefault(key, []).append(word)
            if conf >= 0:
                confs.append(conf / 100.0)

    text = "\n".join(" ".join(words) for words in lines.values())
    mean_conf = round(sum(confs) / len(confs), 3) if confs else 0.0
    return OcrPageResult(text=text.strip(), confidence=mean_conf)
