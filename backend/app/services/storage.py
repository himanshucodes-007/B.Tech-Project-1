import hashlib
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
import pymupdf
from PIL import Image
from io import BytesIO

from app.core.config import get_settings

ALLOWED_MIME_EXTENSIONS = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}

ALLOWED_CATEGORIES = {
    "blood_test",
    "prescription",
    "medical_summary",
    "lab_report",
    "scanned_document",
    "imaging",
    "other",
}


@dataclass
class StoredDocumentResult:
    storage_path: str
    mime_type: str
    sha256: str
    file_size_bytes: int
    page_count: int
    preview_paths: dict[int, str]


def detect_mime_from_magic_bytes(data: bytes) -> str | None:
    """Identify supported document types strictly by magic bytes, not filename."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def sanitize_filename(filename: str | None) -> str:
    raw = Path(filename or "document").name.strip()
    cleaned = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in raw)
    return cleaned[:255] or "document"


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_uploaded_document(
    *,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    data: bytes,
    mime_type: str,
) -> StoredDocumentResult:
    """Persist original file bytes and render per-page PNG previews."""
    settings = get_settings()
    ext = ALLOWED_MIME_EXTENSIONS.get(mime_type)
    if not ext:
        raise ValueError(f"Unsupported MIME type: {mime_type}")

    user_upload_dir = Path(settings.upload_dir) / str(user_id)
    user_upload_dir.mkdir(parents=True, exist_ok=True)
    target_path = user_upload_dir / f"{document_id}{ext}"
    target_path.write_bytes(data)

    doc_preview_dir = Path(settings.preview_dir) / str(user_id) / str(document_id)
    doc_preview_dir.mkdir(parents=True, exist_ok=True)

    preview_paths: dict[int, str] = {}
    if mime_type == "application/pdf":
        try:
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                page_count = max(1, len(pdf))
                for idx, page in enumerate(pdf, start=1):
                    pix = page.get_pixmap(dpi=150, alpha=False)
                    preview_file = doc_preview_dir / f"page_{idx}.png"
                    pix.save(str(preview_file))
                    preview_paths[idx] = str(preview_file)
        except Exception as exc:
            target_path.unlink(missing_ok=True)
            shutil.rmtree(doc_preview_dir, ignore_errors=True)
            raise ValueError(f"Invalid or corrupted PDF file: {exc}") from exc
    else:
        try:
            with Image.open(BytesIO(data)) as img:
                rgb = img.convert("RGB")
                page_count = 1
                preview_file = doc_preview_dir / "page_1.png"
                rgb.save(str(preview_file), format="PNG")
                preview_paths[1] = str(preview_file)
        except Exception as exc:
            target_path.unlink(missing_ok=True)
            shutil.rmtree(doc_preview_dir, ignore_errors=True)
            raise ValueError(f"Invalid or corrupted image file: {exc}") from exc

    return StoredDocumentResult(
        storage_path=str(target_path),
        mime_type=mime_type,
        sha256=compute_sha256(data),
        file_size_bytes=len(data),
        page_count=page_count,
        preview_paths=preview_paths,
    )


def delete_document_files(storage_path: str, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
    """Remove original uploaded file and generated page preview directory."""
    settings = get_settings()
    Path(storage_path).unlink(missing_ok=True)
    preview_dir = Path(settings.preview_dir) / str(user_id) / str(document_id)
    shutil.rmtree(preview_dir, ignore_errors=True)
