"""Copilot documents: upload, list, retry and delete. Indexing itself is in ``copilot_ingestion_service``.

Uploads reuse the application's storage and content-based file detection. The same file (by SHA-256) is stored and
embedded once. Deleting a document removes its vectors first, so nothing searchable outlives the record; if the vector
store cannot be reached the delete is refused and nothing changes.
"""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.deps import provider_error_to_http
from app.copilot.interfaces import ProviderError, VectorStore
from app.copilot.namespace import vector_namespace
from app.core.config import Settings
from app.core.file_types import COPILOT_KINDS, detect_file_type
from app.models.audit import AuditLog
from app.models.copilot import CopilotDocument
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.copilot import CopilotDocumentRead
from app.schemas.person import PersonRead
from app.services import copilot_access, copilot_usage_service
from app.services.attachment_service import clean_filename
from app.services.audit_service import record_audit_event
from app.storage import StorageBackend, new_storage_key

MAX_TITLE_CHARS = 200
MAX_DOCUMENTS = 500
MAX_ATTEMPTS = 5
# A "pending" or "indexing" document that has not changed for this long is not being worked on any more (the server
# restarted before or while indexing it). A job that is running touches its document every 15 seconds (see
# ``copilot_ingestion_service``), so two minutes is eight missed beats.
STALE_INDEXING = timedelta(minutes=2)
MSG_EXHAUSTED = "Indexing stopped without finishing on its last attempt. Delete the document and upload it again."
UPLOAD_WINDOW = timedelta(hours=1)
UPLOAD_AUDIT_ACTION = "copilot_document_uploaded"
UPLOAD_LOCK_KIND = "upload"


def _error(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def _is_stale(document: CopilotDocument, now: datetime) -> bool:
    return document.status in {"pending", "indexing"} and now - document.updated_at > STALE_INDEXING


def can_retry(document: CopilotDocument, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    return (document.status == "failed" or _is_stale(document, now)) and document.attempts < MAX_ATTEMPTS


def vector_ids(document: CopilotDocument) -> list[str]:
    """Every vector id the document may own. Ids are fixed by position so a delete needs no metadata filter."""
    return [f"{document.id}:{index}" for index in range(document.chunk_count)]


def to_read(
    document: CopilotDocument, uploader: User, supplier_name: str | None, *, already_uploaded: bool = False
) -> CopilotDocumentRead:
    return CopilotDocumentRead(
        id=document.id,
        title=document.title,
        filename=document.filename,
        supplier_id=document.supplier_id,
        supplier_name=supplier_name,
        required_permission=document.required_permission,
        status=document.status,
        error_message=document.error_message,
        size_bytes=document.size_bytes,
        page_count=document.page_count,
        chunk_count=document.chunk_count,
        uploaded_by=PersonRead(id=uploader.id, full_name=uploader.full_name),
        created_at=document.created_at,
        indexed_at=document.indexed_at,
        can_retry=can_retry(document),
        already_uploaded=already_uploaded,
    )


@dataclass(frozen=True)
class NewDocument:
    filename: str | None
    data: bytes
    title: str | None
    supplier_id: int | None
    required_permission: str | None


async def _read_model(
    db: AsyncSession, document: CopilotDocument, *, already_uploaded: bool = False
) -> CopilotDocumentRead:
    uploader = await db.get(User, document.uploaded_by)
    supplier = await db.get(Supplier, document.supplier_id) if document.supplier_id else None
    assert uploader is not None  # noqa: S101 - the foreign key guarantees it
    return to_read(document, uploader, supplier.name if supplier else None, already_uploaded=already_uploaded)


async def _enforce_upload_limits(db: AsyncSession, settings: Settings, actor: User) -> None:
    """Refuse the upload when the person has used up their uploads for the hour.

    Uploads are counted from the audit trail, which a delete does not touch, so uploading and deleting in a loop is
    limited like any other upload. The person's lock is held until the new document and its audit row are committed,
    so uploads sent at the same instant are counted one after the other."""
    await copilot_usage_service.lock_user_kind(db, UPLOAD_LOCK_KIND, actor.id)
    since = datetime.now(UTC) - UPLOAD_WINDOW
    recent = await db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.user_id == actor.id, AuditLog.action == UPLOAD_AUDIT_ACTION, AuditLog.created_at >= since)
    )
    if (recent or 0) >= settings.copilot_upload_limit_per_hour:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"You can upload {settings.copilot_upload_limit_per_hour} documents per hour. Try again later.",
            headers={"Retry-After": str(int(UPLOAD_WINDOW.total_seconds()))},
        )
    total = await db.scalar(select(func.count()).select_from(CopilotDocument))
    if (total or 0) >= MAX_DOCUMENTS:
        raise _error(status.HTTP_409_CONFLICT, f"The Copilot can hold at most {MAX_DOCUMENTS} documents")


async def create_document(
    db: AsyncSession, storage: StorageBackend, settings: Settings, actor: User, new: NewDocument
) -> tuple[CopilotDocumentRead, bool]:
    """Store the file and record it as pending. Returns the record and whether it is new; the same file uploaded
    again returns the existing record untouched."""
    if new.required_permission is not None and new.required_permission not in copilot_access.VISIBILITY_PERMISSIONS:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "required_permission must be one of: " + ", ".join(copilot_access.VISIBILITY_PERMISSIONS),
        )
    detected = detect_file_type(new.data, COPILOT_KINDS)
    if detected is None:
        raise _error(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a PDF or a plain text file.")
    if new.supplier_id is not None and await db.get(Supplier, new.supplier_id) is None:
        raise _error(status.HTTP_404_NOT_FOUND, "Supplier not found")

    digest = hashlib.sha256(new.data).hexdigest()
    existing = await db.scalar(select(CopilotDocument).where(CopilotDocument.sha256 == digest))
    if existing is not None:
        if (existing.required_permission, existing.supplier_id) != (new.required_permission, new.supplier_id):
            raise _error(
                status.HTTP_409_CONFLICT,
                "This file is already uploaded with different visibility or supplier. Delete it first to change "
                "who may read it.",
            )
        return await _read_model(db, existing, already_uploaded=True), False
    await _enforce_upload_limits(db, settings, actor)

    content_type, extension = detected
    filename = clean_filename(new.filename)
    title = (new.title or "").strip()[:MAX_TITLE_CHARS] or filename.rsplit(".", 1)[0][:MAX_TITLE_CHARS] or filename
    storage_key = new_storage_key("copilot-documents", extension)
    await storage.save(storage_key, new.data, content_type)
    document = CopilotDocument(
        supplier_id=new.supplier_id,
        title=title,
        filename=filename,
        content_type=content_type,
        size_bytes=len(new.data),
        sha256=digest,
        storage_key=storage_key,
        required_permission=new.required_permission,
        status="pending",
        attempts=0,
        chunk_count=0,
        uploaded_by=actor.id,
    )
    db.add(document)
    try:
        await db.flush()
        await record_audit_event(
            db,
            user_id=actor.id,
            action=UPLOAD_AUDIT_ACTION,
            entity_type="copilot_document",
            entity_id=document.id,
            extra_data={
                "filename": filename,
                "bytes": len(new.data),
                "supplier_id": new.supplier_id,
                "required_permission": new.required_permission,
            },
        )
        await db.commit()
    except IntegrityError:
        # Two uploads of the same file raced; the other one won, so this is the duplicate case after all.
        await db.rollback()
        await storage.delete(storage_key)
        winner = await db.scalar(select(CopilotDocument).where(CopilotDocument.sha256 == digest))
        if winner is None:
            raise
        return await _read_model(db, winner, already_uploaded=True), False
    except Exception:
        await storage.delete(storage_key)
        raise
    await db.refresh(document)
    return await _read_model(db, document), True


async def list_documents(db: AsyncSession, viewer: User) -> list[CopilotDocumentRead]:
    """Managers see every document in any state; everyone else sees the ready ones they are allowed to read."""
    stmt = (
        select(CopilotDocument, User, Supplier.name)
        .join(User, User.id == CopilotDocument.uploaded_by)
        .outerjoin(Supplier, Supplier.id == CopilotDocument.supplier_id)
        .order_by(CopilotDocument.created_at.desc(), CopilotDocument.id.desc())
    )
    if not copilot_access.can_manage(viewer):
        held = copilot_access.held_visibility_permissions(viewer)
        stmt = stmt.where(
            CopilotDocument.status == "ready",
            or_(CopilotDocument.required_permission.is_(None), CopilotDocument.required_permission.in_(held)),
        )
    return [to_read(document, uploader, name) for document, uploader, name in (await db.execute(stmt)).all()]


async def get_document(db: AsyncSession, viewer: User, document_id: int) -> CopilotDocumentRead:
    document = await db.get(CopilotDocument, document_id)
    visible = document is not None and (
        copilot_access.can_manage(viewer) or (document.status == "ready" and copilot_access.can_read(document, viewer))
    )
    if document is None or not visible:
        raise _error(status.HTTP_404_NOT_FOUND, "Document not found")
    return await _read_model(db, document)


async def _locked(db: AsyncSession, document_id: int) -> CopilotDocument:
    document = await db.scalar(
        select(CopilotDocument)
        .where(CopilotDocument.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if document is None:
        raise _error(status.HTTP_404_NOT_FOUND, "Document not found")
    return document


async def request_retry(db: AsyncSession, actor: User, document_id: int) -> CopilotDocumentRead:
    """Put a failed (or abandoned) document back in the queue. The caller then runs the indexing."""
    document = await _locked(db, document_id)
    if not can_retry(document):
        if document.attempts >= MAX_ATTEMPTS:
            raise _error(
                status.HTTP_409_CONFLICT, "This document has failed too many times; delete it and upload it again"
            )
        raise _error(status.HTTP_409_CONFLICT, f"A document that is '{document.status}' cannot be retried")
    document.status = "pending"
    document.error_message = None
    await record_audit_event(
        db,
        user_id=actor.id,
        action="copilot_document_retry_requested",
        entity_type="copilot_document",
        entity_id=document.id,
        extra_data={"attempts": document.attempts},
    )
    await db.commit()
    # The database sets updated_at on every change; read it now, because the stale check below cannot lazy-load.
    await db.refresh(document, ["updated_at"])
    return await _read_model(db, document)


async def _stalled_ids(db: AsyncSession, limit: int, *, exhausted: bool) -> list[int]:
    cutoff = datetime.now(UTC) - STALE_INDEXING
    attempts_left = CopilotDocument.attempts >= MAX_ATTEMPTS if exhausted else CopilotDocument.attempts < MAX_ATTEMPTS
    rows = await db.scalars(
        select(CopilotDocument.id)
        .where(CopilotDocument.status.in_(("pending", "indexing")), CopilotDocument.updated_at < cutoff, attempts_left)
        .order_by(CopilotDocument.updated_at, CopilotDocument.id)
        .limit(limit)
    )
    return list(rows)


async def stalled_document_ids(db: AsyncSession, limit: int) -> list[int]:
    """Documents whose indexing has shown no sign of life for ``STALE_INDEXING`` and that have attempts left, oldest
    first."""
    return await _stalled_ids(db, limit, exhausted=False)


async def exhausted_document_ids(db: AsyncSession, limit: int) -> list[int]:
    """Stalled documents that have used every attempt: nothing will index them again, oldest first."""
    return await _stalled_ids(db, limit, exhausted=True)


async def fail_if_exhausted(db: AsyncSession, document_id: int) -> bool:
    """Close a stalled document that is out of attempts as ``failed`` with a reason, on behalf of the system, so it does
    not say "reading" for ever. Returns False when it is no longer stalled (someone got there first)."""
    document = await _locked(db, document_id)
    if not _is_stale(document, datetime.now(UTC)) or document.attempts < MAX_ATTEMPTS:
        return False
    document.status = "failed"
    document.error_message = MSG_EXHAUSTED
    await record_audit_event(
        db,
        user_id=None,
        action="copilot_document_index_failed",
        entity_type="copilot_document",
        entity_id=document.id,
        extra_data={"reason": MSG_EXHAUSTED, "attempt": document.attempts, "automatic": True},
    )
    await db.commit()
    return True


async def requeue_if_stale(db: AsyncSession, document_id: int) -> int | None:
    """Put a stalled document back in the queue on behalf of the system. Returns the uploader's id (the person the
    indexing is accounted to) when it was queued, or None when it is no longer stalled (someone got there first)."""
    document = await _locked(db, document_id)
    if not _is_stale(document, datetime.now(UTC)) or document.attempts >= MAX_ATTEMPTS:
        return None
    document.status = "pending"
    document.error_message = None
    uploader = document.uploaded_by
    await record_audit_event(
        db,
        user_id=None,
        action="copilot_document_retry_requested",
        entity_type="copilot_document",
        entity_id=document.id,
        extra_data={"attempts": document.attempts, "automatic": True},
    )
    await db.commit()
    return uploader


async def delete_document(
    db: AsyncSession, storage: StorageBackend, vectors: VectorStore, settings: Settings, actor: User, document_id: int
) -> None:
    document = await _locked(db, document_id)
    if document.status == "indexing" and not _is_stale(document, datetime.now(UTC)):
        raise _error(status.HTTP_409_CONFLICT, "This document is being indexed; try again in a moment")
    try:
        await vectors.delete(vector_namespace(settings=settings), vector_ids(document))
    except ProviderError as error:
        await db.rollback()
        raise provider_error_to_http(error) from error
    await record_audit_event(
        db,
        user_id=actor.id,
        action="copilot_document_deleted",
        entity_type="copilot_document",
        entity_id=document.id,
        extra_data={"filename": document.filename, "vectors_removed": document.chunk_count},
    )
    storage_key = document.storage_key
    await db.delete(document)
    await db.commit()
    # The record and its vectors are gone either way; a file that cannot be deleted is an orphan, not a document.
    await storage.delete(storage_key)
