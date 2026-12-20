from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    PolicyChunk,
    PolicyDocument,
    PolicyProcessingStatus,
    PolicyVersion,
    PolicyVersionStatus,
    StaffProfile,
    StaffRole,
)
from app.schemas import (
    PolicyCitationOut,
    PolicyDocumentCreate,
    PolicyDocumentOut,
    PolicyQueryRequest,
    PolicyQueryResponse,
    PolicyVersionOut,
)
from app.security import get_current_user, require_roles
from app.services.audit import record_audit_event
from app.services.policy_pipeline import (
    chunk_pages,
    extract_pages_from_file,
    get_embedding_provider,
)
from app.services.policy_rag import (
    can_actor_access_policy,
    get_answer_generator,
    policy_visibility_filter,
    retrieve_authorized_chunks,
)
from app.services.storage import (
    ALLOWED_POLICY_CONTENT_TYPES,
    delete_private_document,
    resolve_private_document,
    save_private_document,
)

router = APIRouter(prefix="/api/policies", tags=["Policy Intelligence"])


def _doc_to_out(doc: PolicyDocument, *, include_archived: bool = True) -> PolicyDocumentOut:
    versions = sorted(doc.versions, key=lambda v: v.version_number, reverse=True)
    if not include_archived:
        versions = [v for v in versions if v.status == PolicyVersionStatus.ACTIVE]
    active_version = next((v for v in versions if v.status == PolicyVersionStatus.ACTIVE), None)
    return PolicyDocumentOut(
        id=doc.id,
        code=doc.code,
        title=doc.title,
        category=doc.category,
        description=doc.description,
        visibility_scope=doc.visibility_scope,
        department=doc.department,
        source_type=doc.source_type,
        source_attribution=doc.source_attribution,
        license_info=doc.license_info,
        active_version=PolicyVersionOut.model_validate(active_version) if active_version else None,
        versions=[PolicyVersionOut.model_validate(v) for v in versions],
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _process_version_pipeline(db: Session, version: PolicyVersion) -> None:
    version.processing_status = PolicyProcessingStatus.PROCESSING
    version.processing_error = None
    db.flush()

    db.execute(delete(PolicyChunk).where(PolicyChunk.version_id == version.id))
    try:
        if not version.source_document_storage_key or not version.source_document_content_type:
            raise ValueError("Policy version has no source document attached.")
        file_path = resolve_private_document(version.source_document_storage_key)
        pages = extract_pages_from_file(file_path, version.source_document_content_type)
        chunks = chunk_pages(pages)
        embedder = get_embedding_provider()
        embeddings = embedder.embed_texts([c.content for c in chunks])

        for chunk, vec in zip(chunks, embeddings, strict=True):
            db.add(
                PolicyChunk(
                    version_id=version.id,
                    chunk_index=chunk.chunk_index,
                    page_number=chunk.page_number,
                    section_title=chunk.section_title,
                    content=chunk.content,
                    token_count=chunk.token_count,
                    has_injection_signal=chunk.has_injection_signal,
                    embedding=vec,
                )
            )
        version.chunk_count = len(chunks)
        version.processing_status = PolicyProcessingStatus.READY
        version.processing_error = None
    except Exception as exc:
        db.execute(delete(PolicyChunk).where(PolicyChunk.version_id == version.id))
        version.chunk_count = 0
        version.processing_status = PolicyProcessingStatus.FAILED
        version.processing_error = str(exc)[:500]


@router.get("", response_model=list[PolicyDocumentOut])
def list_policies(
    include_archived: bool = Query(default=False),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PolicyDocumentOut]:
    stmt = (
        select(PolicyDocument)
        .options(joinedload(PolicyDocument.versions))
        .order_by(PolicyDocument.category, PolicyDocument.title)
    )
    vis_filter = policy_visibility_filter(current_user)
    if vis_filter is not None:
        stmt = stmt.where(vis_filter)

    docs = db.scalars(stmt).unique().all()
    show_archived = include_archived and current_user.role == StaffRole.ADMIN
    return [_doc_to_out(d, include_archived=show_archived) for d in docs]


@router.post("", response_model=PolicyDocumentOut, status_code=status.HTTP_201_CREATED)
def register_policy(
    payload: PolicyDocumentCreate,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> PolicyDocumentOut:
    doc = PolicyDocument(
        code=payload.code.strip().upper(),
        title=payload.title.strip(),
        category=payload.category.strip(),
        description=payload.description.strip(),
        visibility_scope=payload.visibility_scope,
        department=payload.department.strip() if payload.department else None,
        source_type=payload.source_type,
        source_attribution=payload.source_attribution.strip()
        if payload.source_attribution
        else None,
        license_info=payload.license_info.strip() if payload.license_info else None,
        created_by_id=current_user.id,
    )
    db.add(doc)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A policy document with this code already exists.",
        ) from exc

    record_audit_event(
        db,
        actor=current_user,
        action="POLICY_CREATED",
        entity_type="policy_document",
        entity_id=doc.id,
        summary=f"Registered policy {doc.code} ({doc.title}).",
        details={"visibility_scope": doc.visibility_scope.value, "department": doc.department},
    )
    db.commit()
    loaded = db.scalar(
        select(PolicyDocument)
        .options(joinedload(PolicyDocument.versions))
        .where(PolicyDocument.id == doc.id)
    )
    return _doc_to_out(loaded)


@router.get("/{doc_id}", response_model=PolicyDocumentOut)
def get_policy(
    doc_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PolicyDocumentOut:
    doc = db.scalar(
        select(PolicyDocument)
        .options(joinedload(PolicyDocument.versions))
        .where(PolicyDocument.id == doc_id)
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Policy document not found."
        )
    if not can_actor_access_policy(current_user, doc):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this policy document.",
        )
    return _doc_to_out(doc, include_archived=(current_user.role == StaffRole.ADMIN))


@router.post(
    "/{doc_id}/versions", response_model=PolicyVersionOut, status_code=status.HTTP_201_CREATED
)
async def upload_policy_version(
    doc_id: int,
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> PolicyVersionOut:
    doc_stmt = select(PolicyDocument).where(PolicyDocument.id == doc_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        doc_stmt = doc_stmt.with_for_update(of=PolicyDocument)
    doc = db.scalar(doc_stmt)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Policy document not found."
        )

    stored = await save_private_document(file, allowed_types=ALLOWED_POLICY_CONTENT_TYPES)
    try:
        max_ver = db.scalar(
            select(func.coalesce(func.max(PolicyVersion.version_number), 0)).where(
                PolicyVersion.document_id == doc.id
            )
        )
        new_version = PolicyVersion(
            document_id=doc.id,
            version_number=int(max_ver or 0) + 1,
            status=PolicyVersionStatus.ARCHIVED,
            processing_status=PolicyProcessingStatus.PENDING,
            source_document_original_name=stored.original_name,
            source_document_storage_key=stored.storage_key,
            source_document_content_type=stored.content_type,
            source_document_size_bytes=stored.size_bytes,
            source_document_sha256=stored.sha256,
            uploaded_by_id=current_user.id,
        )
        db.add(new_version)
        db.flush()

        _process_version_pipeline(db, new_version)

        # Promote to ACTIVE and archive prior active version only when processing succeeded.
        if new_version.processing_status == PolicyProcessingStatus.READY:
            active_versions = db.scalars(
                select(PolicyVersion).where(
                    PolicyVersion.document_id == doc.id,
                    PolicyVersion.status == PolicyVersionStatus.ACTIVE,
                    PolicyVersion.id != new_version.id,
                )
            ).all()
            now = datetime.now(UTC)
            for old_ver in active_versions:
                old_ver.status = PolicyVersionStatus.ARCHIVED
                old_ver.archived_at = now
            db.flush()
            new_version.status = PolicyVersionStatus.ACTIVE

        record_audit_event(
            db,
            actor=current_user,
            action="POLICY_VERSION_UPLOADED",
            entity_type="policy_version",
            entity_id=new_version.id,
            summary=(
                f"Uploaded v{new_version.version_number} for policy {doc.code} "
                f"({new_version.processing_status.value})."
            ),
            details={
                "document_id": doc.id,
                "version_number": new_version.version_number,
                "processing_status": new_version.processing_status.value,
                "chunk_count": new_version.chunk_count,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        delete_private_document(stored.storage_key)
        raise

    db.refresh(new_version)
    return PolicyVersionOut.model_validate(new_version)


@router.post("/versions/{version_id}/archive", response_model=PolicyVersionOut)
def archive_policy_version(
    version_id: int,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> PolicyVersionOut:
    ver_stmt = select(PolicyVersion).where(PolicyVersion.id == version_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        ver_stmt = ver_stmt.with_for_update(of=PolicyVersion)
    version = db.scalar(ver_stmt)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Policy version not found."
        )
    if version.status == PolicyVersionStatus.ARCHIVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Policy version is already archived.",
        )

    version.status = PolicyVersionStatus.ARCHIVED
    version.archived_at = datetime.now(UTC)
    record_audit_event(
        db,
        actor=current_user,
        action="POLICY_VERSION_ARCHIVED",
        entity_type="policy_version",
        entity_id=version.id,
        summary=f"Archived policy version #{version.id} (v{version.version_number}).",
    )
    db.commit()
    db.refresh(version)
    return PolicyVersionOut.model_validate(version)


@router.post("/versions/{version_id}/reprocess", response_model=PolicyVersionOut)
def reprocess_policy_version(
    version_id: int,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> PolicyVersionOut:
    ver_stmt = select(PolicyVersion).where(PolicyVersion.id == version_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        ver_stmt = ver_stmt.with_for_update(of=PolicyVersion)
    version = db.scalar(ver_stmt)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Policy version not found."
        )

    _process_version_pipeline(db, version)
    if (
        version.processing_status == PolicyProcessingStatus.READY
        and version.status == PolicyVersionStatus.ARCHIVED
    ):
        has_active = db.scalar(
            select(PolicyVersion.id).where(
                PolicyVersion.document_id == version.document_id,
                PolicyVersion.status == PolicyVersionStatus.ACTIVE,
            )
        )
        if has_active is None:
            version.status = PolicyVersionStatus.ACTIVE
            version.archived_at = None
    record_audit_event(
        db,
        actor=current_user,
        action="POLICY_VERSION_REPROCESSED",
        entity_type="policy_version",
        entity_id=version.id,
        summary=(
            f"Reprocessed policy version #{version.id} "
            f"(status={version.processing_status.value}, chunks={version.chunk_count})."
        ),
    )
    db.commit()
    db.refresh(version)
    return PolicyVersionOut.model_validate(version)


@router.get("/versions/{version_id}/document")
def download_policy_document(
    version_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    version = db.scalar(
        select(PolicyVersion)
        .options(joinedload(PolicyVersion.document))
        .where(PolicyVersion.id == version_id)
    )
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Policy version not found."
        )
    if not can_actor_access_policy(current_user, version.document):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to download this policy document.",
        )
    if version.status == PolicyVersionStatus.ARCHIVED and current_user.role != StaffRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Archived policy versions can only be downloaded by administrators.",
        )
    if not version.source_document_storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No source file is attached to this policy version.",
        )
    file_path = resolve_private_document(version.source_document_storage_key)
    return FileResponse(
        path=file_path,
        media_type=version.source_document_content_type or "application/octet-stream",
        filename=version.source_document_original_name or f"policy-v{version.version_number}",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.post("/query", response_model=PolicyQueryResponse)
def query_policies(
    payload: PolicyQueryRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PolicyQueryResponse:
    retrieved = retrieve_authorized_chunks(
        db,
        actor=current_user,
        query=payload.query,
        top_k=payload.top_k,
    )
    generator = get_answer_generator()
    result = generator.generate(payload.query, retrieved)

    record_audit_event(
        db,
        actor=current_user,
        action="POLICY_QUERIED",
        entity_type="policy_query",
        entity_id=current_user.id,
        summary=f"Queried policy knowledge base ({result.status}, citations={len(result.citations)}).",
        details={
            "status": result.status,
            "generation_mode": result.generation_mode,
            "citation_count": len(result.citations),
            "injection_filtered_count": result.injection_filtered_count,
        },
    )
    db.commit()

    return PolicyQueryResponse(
        query=payload.query,
        status=result.status,
        generation_mode=result.generation_mode,
        answer=result.answer,
        citations=[
            PolicyCitationOut(
                document_id=c.document_id,
                document_code=c.document_code,
                document_title=c.document_title,
                version_number=c.version_number,
                page_number=c.page_number,
                section_title=c.section_title,
                chunk_id=c.chunk_id,
                excerpt=c.excerpt,
                source_type=c.source_type,
                source_attribution=c.source_attribution,
                license_info=c.license_info,
                score=c.score,
            )
            for c in result.citations
        ],
        injection_filtered_count=result.injection_filtered_count,
    )
