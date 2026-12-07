"""Document upload, retry, and management routes (strictly user-isolated)."""

from __future__ import annotations
import logging
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from app.models.database import get_db
from app.models.tables import Conversation, Document, DocumentChunk, User
from app.schemas.schemas import DocumentOut
from app.services.auth_service import get_current_user
from app.services.document_service import save_upload, process_document, _delete_chroma_collection
from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])
settings = get_settings()

ALLOWED_EXTENSIONS = {".pdf", ".txt"}


def _to_document_out(doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        filename=doc.filename,
        file_size=doc.file_size,
        page_count=doc.page_count,
        status=doc.status,
        error_message=doc.error_message,
        created_at=doc.created_at,
    )


@router.post("/upload", response_model=DocumentOut)
async def upload_document(
    file: UploadFile = File(...),
    conversation_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload and durably process a document owned by the authenticated user."""
    filename = file.filename or "document.pdf"
    logger.info("UPLOAD_STARTED user_id=%s filename=%s", current_user.id, filename)

    if conversation_id:
        conv = await db.get(Conversation, conversation_id)
        if conv and conv.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Not authorized to attach files to this conversation.")
        if not conv:
            # Stale conversation ID from client must not block file upload
            conversation_id = None

    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type. Allowed: PDF, TXT.")

    content = await file.read()
    if len(content) > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size is {settings.max_file_size_mb}MB.",
        )

    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    file_path = await save_upload(content, filename)

    doc = Document(
        user_id=current_user.id,
        filename=filename,
        file_path=str(file_path),
        file_size=len(content),
        conversation_id=conversation_id,
        status="processing",
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    logger.info("DOCUMENT_CREATED doc_id=%s user_id=%s filename=%s", doc.id, current_user.id, filename)

    # Durable inline processing within request lifecycle so restarts cannot orphan BackgroundTasks.
    # If the server crashes mid-request, startup recovery marks any leftover 'processing' row as failed/retryable.
    await process_document(doc.id, file_path, filename, db)
    await db.refresh(doc)

    return _to_document_out(doc)


@router.post("/{document_id}/retry", response_model=DocumentOut)
async def retry_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retry processing a failed document if its original file is still available."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to retry this document.")

    file_path = Path(doc.file_path) if doc.file_path else None
    if not file_path or not file_path.exists():
        doc.status = "failed"
        doc.error_message = "Original file is no longer available on the server. Please re-upload."
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail="Original file is no longer available on the server. Please re-upload.",
        )

    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    _delete_chroma_collection(doc.id)
    doc.status = "processing"
    doc.error_message = None
    await db.commit()

    await process_document(doc.id, file_path, doc.filename, db)
    await db.refresh(doc)
    return _to_document_out(doc)


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List documents belonging ONLY to the authenticated user."""
    result = await db.execute(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    )
    docs = result.scalars().all()
    return [_to_document_out(d) for d in docs]


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a document's status after verifying ownership."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this document.")
    return _to_document_out(doc)


@router.delete("/{document_id}")
async def delete_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete an owned document, its chunks, and its vector collection."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to delete this document.")

    _delete_chroma_collection(doc.id)
    try:
        if doc.file_path and os.path.exists(doc.file_path):
            os.remove(doc.file_path)
    except Exception as e:
        logger.warning("File deletion error: %s", e)

    await db.delete(doc)
    await db.commit()
    return {"deleted": True}


@router.delete("")
async def delete_all_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete all documents belonging ONLY to the authenticated user."""
    result = await db.execute(select(Document).where(Document.user_id == current_user.id))
    docs = result.scalars().all()
    doc_ids = [d.id for d in docs]
    for doc in docs:
        _delete_chroma_collection(doc.id)
        try:
            if doc.file_path and os.path.exists(doc.file_path):
                os.remove(doc.file_path)
        except Exception:
            pass

    if doc_ids:
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(doc_ids)))
        await db.execute(delete(Document).where(Document.id.in_(doc_ids)))
        await db.commit()
    return {"deleted": True}
