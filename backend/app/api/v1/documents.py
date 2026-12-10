from datetime import date, datetime, timezone
from pathlib import Path
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.dependencies import get_current_user
from app.db.models.audit import DocumentShare
from app.db.models.document import DocumentPage, MedicalDocument
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.document import (
    DocumentDetail,
    DocumentPageInfo,
    DocumentShareCreateRequest,
    DocumentShareItem,
    DocumentSummary,
    MultiUploadResponse,
)
from app.services.audit import log_audit
from app.services.rag.qdrant_store import delete_document_vectors
from app.services.storage import (
    ALLOWED_CATEGORIES,
    compute_sha256,
    delete_document_files,
    detect_mime_from_magic_bytes,
    sanitize_filename,
    save_uploaded_document,
)

router = APIRouter(prefix="/documents", tags=["documents"])


def _to_summary(doc: MedicalDocument, current_user_id: uuid.UUID, owner_email: str | None = None) -> DocumentSummary:
    return DocumentSummary(
        id=doc.id,
        user_id=doc.user_id,
        title=doc.title,
        category=doc.category,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        document_date=doc.document_date,
        date_source=doc.date_source,
        processing_status=doc.processing_status,
        uploaded_at=doc.uploaded_at,
        is_shared_with_me=doc.user_id != current_user_id,
        owner_email=owner_email,
    )


def _get_accessible_document(
    db: Session,
    *,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    require_owner: bool = False,
) -> MedicalDocument:
    doc = db.scalar(
        select(MedicalDocument)
        .options(selectinload(MedicalDocument.pages), selectinload(MedicalDocument.user))
        .where(MedicalDocument.id == document_id)
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if doc.user_id == user_id:
        return doc

    if require_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the document owner can perform this action.")

    now = datetime.now(timezone.utc)
    share = db.scalar(
        select(DocumentShare).where(
            and_(
                DocumentShare.document_id == document_id,
                DocumentShare.shared_with_user_id == user_id,
                or_(DocumentShare.expires_at.is_(None), DocumentShare.expires_at > now),
            )
        )
    )
    if not share:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this document.")

    return doc


@router.post("/upload", response_model=MultiUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    request: Request,
    files: list[UploadFile] = File(...),
    category: str = Form(default="other"),
    document_date: date | None = Form(default=None),
    title: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MultiUploadResponse:
    settings = get_settings()
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files provided.")

    norm_category = category.strip().lower()
    if norm_category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category. Allowed: {', '.join(sorted(ALLOWED_CATEGORIES))}",
        )

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    uploaded_docs: list[DocumentSummary] = []
    skipped_duplicates: list[dict[str, str]] = []

    for idx, upload in enumerate(files):
        raw_bytes = await upload.read()
        if not raw_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File '{upload.filename}' is empty.",
            )
        if len(raw_bytes) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File '{upload.filename}' exceeds {settings.max_upload_size_mb} MB limit.",
            )

        detected_mime = detect_mime_from_magic_bytes(raw_bytes)
        if not detected_mime:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"File '{upload.filename}' is not a valid PDF, PNG, JPEG, or WEBP document.",
            )

        sha256 = compute_sha256(raw_bytes)
        existing = db.scalar(
            select(MedicalDocument).where(
                and_(
                    MedicalDocument.user_id == current_user.id,
                    MedicalDocument.sha256 == sha256,
                )
            )
        )
        safe_name = sanitize_filename(upload.filename)
        if existing:
            skipped_duplicates.append(
                {
                    "filename": safe_name,
                    "existing_document_id": str(existing.id),
                    "reason": "Identical file already exists in your records.",
                }
            )
            continue

        doc_id = uuid.uuid4()
        try:
            stored = save_uploaded_document(
                user_id=current_user.id,
                document_id=doc_id,
                data=raw_bytes,
                mime_type=detected_mime,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        doc_title = (
            title.strip()
            if title and title.strip() and len(files) == 1
            else (f"{title.strip()} ({idx + 1})" if title and title.strip() else Path(safe_name).stem)
        )

        doc = MedicalDocument(
            id=doc_id,
            user_id=current_user.id,
            title=doc_title[:255],
            category=norm_category,
            original_filename=safe_name,
            storage_path=stored.storage_path,
            mime_type=stored.mime_type,
            sha256=stored.sha256,
            file_size_bytes=stored.file_size_bytes,
            page_count=stored.page_count,
            document_date=document_date,
            date_source="user_supplied" if document_date else None,
            processing_status="uploaded",
        )
        db.add(doc)
        db.flush()

        for page_no in range(1, stored.page_count + 1):
            db.add(
                DocumentPage(
                    document_id=doc.id,
                    page_number=page_no,
                    extraction_method="pending",
                    image_preview_path=stored.preview_paths.get(page_no),
                )
            )

        db.commit()
        db.refresh(doc)

        log_audit(
            db,
            user_id=current_user.id,
            action="document.upload",
            resource_type="document",
            resource_id=str(doc.id),
            request=request,
        )
        uploaded_docs.append(_to_summary(doc, current_user.id, current_user.email))

    return MultiUploadResponse(uploaded=uploaded_docs, skipped_duplicates=skipped_duplicates)


@router.get("", response_model=list[DocumentSummary])
def list_documents(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None),
    processing_status: str | None = Query(default=None, alias="status"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    include_shared: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    now = datetime.now(timezone.utc)
    if include_shared:
        shared_doc_ids = select(DocumentShare.document_id).where(
            and_(
                DocumentShare.shared_with_user_id == current_user.id,
                or_(DocumentShare.expires_at.is_(None), DocumentShare.expires_at > now),
            )
        )
        ownership_filter = or_(
            MedicalDocument.user_id == current_user.id,
            MedicalDocument.id.in_(shared_doc_ids),
        )
    else:
        ownership_filter = MedicalDocument.user_id == current_user.id

    stmt = (
        select(MedicalDocument)
        .options(selectinload(MedicalDocument.user))
        .where(ownership_filter)
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                MedicalDocument.title.ilike(pattern),
                MedicalDocument.original_filename.ilike(pattern),
            )
        )
    if category and category != "all":
        stmt = stmt.where(MedicalDocument.category == category)
    if processing_status and processing_status != "all":
        stmt = stmt.where(MedicalDocument.processing_status == processing_status)
    if date_from:
        stmt = stmt.where(MedicalDocument.document_date >= date_from)
    if date_to:
        stmt = stmt.where(MedicalDocument.document_date <= date_to)

    docs = db.scalars(
        stmt.order_by(desc(MedicalDocument.uploaded_at)).offset(offset).limit(limit)
    ).all()

    return [
        _to_summary(d, current_user.id, d.user.email if d.user else None)
        for d in docs
    ]


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document_detail(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    doc = _get_accessible_document(db, document_id=document_id, user_id=current_user.id)
    log_audit(
        db,
        user_id=current_user.id,
        action="document.view",
        resource_type="document",
        resource_id=str(doc.id),
        request=request,
    )
    pages_sorted = sorted(doc.pages, key=lambda p: p.page_number)
    return DocumentDetail(
        **_to_summary(doc, current_user.id, doc.user.email if doc.user else None).model_dump(),
        sha256=doc.sha256,
        pages=[
            DocumentPageInfo(
                id=p.id,
                page_number=p.page_number,
                extraction_method=p.extraction_method,
                ocr_confidence=p.ocr_confidence,
                has_preview=bool(p.image_preview_path and Path(p.image_preview_path).exists()),
            )
            for p in pages_sorted
        ],
    )


@router.get("/{document_id}/file")
def download_original_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc = _get_accessible_document(db, document_id=document_id, user_id=current_user.id)
    file_path = Path(doc.storage_path)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original file missing on disk.")

    log_audit(
        db,
        user_id=current_user.id,
        action="document.download",
        resource_type="document",
        resource_id=str(doc.id),
        request=request,
    )
    return FileResponse(
        path=str(file_path),
        media_type=doc.mime_type,
        filename=doc.original_filename,
        content_disposition_type="inline",
    )


@router.get("/{document_id}/pages/{page_number}/preview")
def get_page_preview(
    document_id: uuid.UUID,
    page_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc = _get_accessible_document(db, document_id=document_id, user_id=current_user.id)
    page = next((p for p in doc.pages if p.page_number == page_number), None)
    if not page or not page.image_preview_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page preview not found.")

    preview_path = Path(page.image_preview_path)
    if not preview_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page preview file missing.")

    return FileResponse(path=str(preview_path), media_type="image/png")


@router.post("/{document_id}/share", response_model=DocumentShareItem, status_code=status.HTTP_201_CREATED)
def share_document(
    document_id: uuid.UUID,
    payload: DocumentShareCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentShareItem:
    doc = _get_accessible_document(
        db, document_id=document_id, user_id=current_user.id, require_owner=True
    )
    target_email = payload.target_email.strip().lower()
    if target_email == current_user.email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot share a document with yourself.")

    target_user = db.scalar(select(User).where(User.email == target_email))
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")

    existing = db.scalar(
        select(DocumentShare).where(
            and_(
                DocumentShare.document_id == doc.id,
                DocumentShare.shared_with_user_id == target_user.id,
            )
        )
    )
    if existing:
        existing.expires_at = payload.expires_at
        db.add(existing)
        db.commit()
        db.refresh(existing)
        share = existing
    else:
        share = DocumentShare(
            owner_user_id=current_user.id,
            shared_with_user_id=target_user.id,
            document_id=doc.id,
            permission=payload.permission,
            expires_at=payload.expires_at,
        )
        db.add(share)
        db.commit()
        db.refresh(share)

    log_audit(
        db,
        user_id=current_user.id,
        action="document.share",
        resource_type="document",
        resource_id=str(doc.id),
        request=request,
    )
    return DocumentShareItem(
        id=share.id,
        document_id=share.document_id,
        shared_with_user_id=share.shared_with_user_id,
        shared_with_email=target_user.email,
        permission=share.permission,
        expires_at=share.expires_at,
        created_at=share.created_at,
    )


@router.get("/{document_id}/shares", response_model=list[DocumentShareItem])
def list_document_shares(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentShareItem]:
    doc = _get_accessible_document(
        db, document_id=document_id, user_id=current_user.id, require_owner=True
    )
    rows = db.execute(
        select(DocumentShare, User.email)
        .join(User, User.id == DocumentShare.shared_with_user_id)
        .where(DocumentShare.document_id == doc.id)
    ).all()
    return [
        DocumentShareItem(
            id=share.id,
            document_id=share.document_id,
            shared_with_user_id=share.shared_with_user_id,
            shared_with_email=email,
            permission=share.permission,
            expires_at=share.expires_at,
            created_at=share.created_at,
        )
        for share, email in rows
    ]


@router.delete("/{document_id}/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_document_share(
    document_id: uuid.UUID,
    share_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    doc = _get_accessible_document(
        db, document_id=document_id, user_id=current_user.id, require_owner=True
    )
    share = db.scalar(
        select(DocumentShare).where(
            and_(DocumentShare.id == share_id, DocumentShare.document_id == doc.id)
        )
    )
    if not share:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share entry not found.")
    db.delete(share)
    db.commit()
    log_audit(
        db,
        user_id=current_user.id,
        action="document.share_revoke",
        resource_type="document",
        resource_id=str(doc.id),
        request=request,
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    doc = _get_accessible_document(
        db, document_id=document_id, user_id=current_user.id, require_owner=True
    )
    storage_path = doc.storage_path
    owner_id = doc.user_id
    doc_id = doc.id

    db.delete(doc)
    db.commit()
    delete_document_files(storage_path, owner_id, doc_id)
    try:
        delete_document_vectors(user_id=owner_id, document_id=doc_id)
    except Exception:
        pass

    log_audit(
        db,
        user_id=current_user.id,
        action="document.delete",
        resource_type="document",
        resource_id=str(doc_id),
        request=request,
    )
