"""Copilot documents API: upload, list, retry and delete the files the Copilot reads.

Every route answers 404 while the Copilot is off. Uploading, retrying and deleting need ``copilot:documents``; listing
and reading need that or ``copilot:ask`` and show only the documents the caller may read. Indexing runs after the
response, so an upload returns at once with the document ``pending`` and the page polls its status.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile, status

from app.copilot.deps import CopilotSettings, SessionFactory, require_copilot_enabled
from app.copilot.providers import CopilotProviders
from app.core.deps import CurrentUser, DbSession, has_permission, require_permission
from app.core.uploads import read_upload
from app.models.user import User
from app.schemas.copilot import CopilotDocumentRead
from app.services import copilot_document_service as documents
from app.services import copilot_ingestion_service
from app.storage import StorageBackend, get_storage

router = APIRouter(prefix="/copilot/documents", tags=["copilot"], dependencies=[Depends(require_copilot_enabled)])

# Checked before the storage and provider dependencies are built (see copilot_agent.py).
_require_manage = require_permission("copilot:documents")
RequireManage = Annotated[User, Depends(_require_manage)]
MANAGE_ONLY = [Depends(_require_manage)]
Storage = Annotated[StorageBackend, Depends(get_storage)]


async def _reader(user: CurrentUser) -> User:
    if not (has_permission(user, "copilot:ask") or has_permission(user, "copilot:documents")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to the Copilot")
    return user


Reader = Annotated[User, Depends(_reader)]


@router.get("", response_model=list[CopilotDocumentRead])
async def list_documents(db: DbSession, user: Reader) -> list[CopilotDocumentRead]:
    return await documents.list_documents(db, user)


@router.post("", response_model=CopilotDocumentRead, status_code=status.HTTP_201_CREATED, dependencies=MANAGE_ONLY)
async def upload_document(
    response: Response,
    background: BackgroundTasks,
    db: DbSession,
    storage: Storage,
    settings: CopilotSettings,
    providers: CopilotProviders,
    session_factory: SessionFactory,
    actor: RequireManage,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=documents.MAX_TITLE_CHARS)] = None,
    supplier_id: Annotated[int | None, Form(ge=1)] = None,
    required_permission: Annotated[str | None, Form(max_length=50)] = None,
) -> CopilotDocumentRead:
    data = await read_upload(file, settings.copilot_max_document_bytes)
    new = documents.NewDocument(file.filename, data, title, supplier_id, required_permission or None)
    document, created = await documents.create_document(db, storage, settings, actor, new)
    if not created:
        response.status_code = status.HTTP_200_OK
        return document
    background.add_task(
        copilot_ingestion_service.ingest_document,
        session_factory,
        storage,
        providers.embeddings,
        providers.vectors,
        settings,
        document.id,
        actor.id,
    )
    return document


@router.get("/{document_id}", response_model=CopilotDocumentRead)
async def get_document(document_id: int, db: DbSession, user: Reader) -> CopilotDocumentRead:
    return await documents.get_document(db, user, document_id)


@router.post("/{document_id}/retry", response_model=CopilotDocumentRead, dependencies=MANAGE_ONLY)
async def retry_document(
    document_id: int,
    background: BackgroundTasks,
    db: DbSession,
    storage: Storage,
    settings: CopilotSettings,
    providers: CopilotProviders,
    session_factory: SessionFactory,
    actor: RequireManage,
) -> CopilotDocumentRead:
    document = await documents.request_retry(db, actor, document_id)
    background.add_task(
        copilot_ingestion_service.ingest_document,
        session_factory,
        storage,
        providers.embeddings,
        providers.vectors,
        settings,
        document.id,
        actor.id,
    )
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=MANAGE_ONLY)
async def delete_document(
    document_id: int,
    db: DbSession,
    storage: Storage,
    settings: CopilotSettings,
    providers: CopilotProviders,
    actor: RequireManage,
) -> Response:
    await documents.delete_document(db, storage, providers.vectors, settings, actor, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
