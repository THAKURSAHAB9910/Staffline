from datetime import timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import CredentialStatus, CredentialType, StaffCredential, StaffProfile, StaffRole
from app.schemas import (
    CredentialTransitionRequest,
    StaffCredentialOut,
    StaffCredentialResubmit,
    StaffCredentialSubmit,
)
from app.security import assert_can_review_credential, assert_can_view_staff, get_current_user
from app.services.audit import record_audit_event
from app.services.lifecycle import effective_credential_status, transition_credential_status
from app.services.storage import (
    delete_private_document,
    resolve_private_document,
    save_private_document,
)

router = APIRouter(prefix="/api/credentials", tags=["Staff Credentials"])


def _to_out(cred: StaffCredential) -> StaffCredentialOut:
    return StaffCredentialOut(
        id=cred.id,
        staff_id=cred.staff_id,
        staff_name=cred.staff.full_name,
        staff_code=cred.staff.staff_code,
        staff_department=cred.staff.department,
        credential_type_id=cred.credential_type_id,
        credential_type_code=cred.credential_type.code,
        credential_type_name=cred.credential_type.name,
        credential_category=cred.credential_type.category,
        requires_verification=cred.credential_type.requires_verification,
        issue_date=cred.issue_date,
        expiry_date=cred.expiry_date,
        submission_status=cred.submission_status,
        verification_status=cred.verification_status,
        effective_status=effective_credential_status(cred),
        verified_by_id=cred.verified_by_id,
        verified_by_name=cred.verified_by.full_name if cred.verified_by else None,
        verified_at=cred.verified_at,
        rejection_reason=cred.rejection_reason,
        has_source_document=bool(cred.source_document_storage_key),
        source_document_original_name=cred.source_document_original_name,
        source_document_content_type=cred.source_document_content_type,
        source_document_size_bytes=cred.source_document_size_bytes,
        notes=cred.notes,
        created_at=cred.created_at,
        updated_at=cred.updated_at,
    )


def _load_credential_or_404(
    db: Session, cred_id: int, *, for_update: bool = False
) -> StaffCredential:
    if for_update and db.bind is not None and db.bind.dialect.name != "sqlite":
        locked = db.scalar(
            select(StaffCredential)
            .where(StaffCredential.id == cred_id)
            .with_for_update(of=StaffCredential)
        )
        if locked is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Staff credential not found."
            )
    cred = db.scalar(
        select(StaffCredential)
        .options(
            joinedload(StaffCredential.staff),
            joinedload(StaffCredential.credential_type),
            joinedload(StaffCredential.verified_by),
        )
        .where(StaffCredential.id == cred_id)
    )
    if cred is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff credential not found."
        )
    return cred


@router.get("", response_model=list[StaffCredentialOut])
def list_credentials(
    staff_id: int | None = Query(default=None),
    status_filter: CredentialStatus | None = Query(default=None, alias="status"),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StaffCredentialOut]:
    stmt = (
        select(StaffCredential)
        .join(StaffCredential.staff)
        .options(
            joinedload(StaffCredential.staff),
            joinedload(StaffCredential.credential_type),
            joinedload(StaffCredential.verified_by),
        )
        .order_by(StaffCredential.updated_at.desc(), StaffCredential.id.desc())
    )

    if current_user.role == StaffRole.STAFF:
        stmt = stmt.where(StaffCredential.staff_id == current_user.id)
    elif current_user.role == StaffRole.MANAGER:
        stmt = stmt.where(StaffProfile.department == current_user.department)

    if staff_id is not None:
        target = db.get(StaffProfile, staff_id)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
            )
        assert_can_view_staff(current_user, target)
        stmt = stmt.where(StaffCredential.staff_id == staff_id)

    rows = db.scalars(stmt).unique().all()
    results = [_to_out(row) for row in rows]
    if status_filter is not None:
        results = [item for item in results if item.effective_status == status_filter]
    return results


@router.post("", response_model=StaffCredentialOut, status_code=status.HTTP_201_CREATED)
def submit_credential(
    payload: StaffCredentialSubmit,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffCredentialOut:
    ctype = db.get(CredentialType, payload.credential_type_id)
    if ctype is None or not ctype.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active credential type not found.",
        )

    expiry_date = payload.expiry_date
    if expiry_date is None and ctype.validity_period_days is not None:
        expiry_date = payload.issue_date + timedelta(days=ctype.validity_period_days)
    if ctype.requires_expiry_date and expiry_date is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{ctype.name} requires an expiry date.",
        )

    existing_active = db.scalar(
        select(StaffCredential).where(
            StaffCredential.staff_id == current_user.id,
            StaffCredential.credential_type_id == ctype.id,
            StaffCredential.verification_status.in_(
                [CredentialStatus.PENDING, CredentialStatus.UNDER_REVIEW, CredentialStatus.VERIFIED]
            ),
        )
    )
    if existing_active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active or pending submission for this credential type already exists.",
        )

    cred = StaffCredential(
        staff_id=current_user.id,
        credential_type_id=ctype.id,
        issue_date=payload.issue_date,
        expiry_date=expiry_date,
        submission_status="SUBMITTED",
        verification_status=CredentialStatus.PENDING,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(cred)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate active credential submission is not permitted.",
        ) from exc

    record_audit_event(
        db,
        actor=current_user,
        action="CREDENTIAL_SUBMITTED",
        entity_type="staff_credential",
        entity_id=cred.id,
        summary=f"Submitted {ctype.code} credential for {current_user.staff_code}.",
        details={"credential_type_id": ctype.id, "issue_date": payload.issue_date.isoformat()},
    )
    db.commit()
    return _to_out(_load_credential_or_404(db, cred.id))


@router.post("/{cred_id}/document", response_model=StaffCredentialOut)
async def upload_credential_document(
    cred_id: int,
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffCredentialOut:
    cred = _load_credential_or_404(db, cred_id, for_update=True)
    if cred.staff_id != current_user.id and current_user.role != StaffRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the credential owner or an administrator can upload source evidence.",
        )
    if cred.verification_status not in {
        CredentialStatus.PENDING,
        CredentialStatus.REJECTED,
        CredentialStatus.EXPIRED,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Documents can only be uploaded for PENDING, REJECTED, or EXPIRED credentials.",
        )

    previous_key = cred.source_document_storage_key
    stored = await save_private_document(file)
    cred.source_document_original_name = stored.original_name
    cred.source_document_storage_key = stored.storage_key
    cred.source_document_content_type = stored.content_type
    cred.source_document_size_bytes = stored.size_bytes
    cred.source_document_sha256 = stored.sha256

    record_audit_event(
        db,
        actor=current_user,
        action="CREDENTIAL_DOCUMENT_UPLOADED",
        entity_type="staff_credential",
        entity_id=cred.id,
        summary=f"Uploaded source evidence for credential #{cred.id} ({cred.credential_type.code}).",
        details={"content_type": stored.content_type, "size_bytes": stored.size_bytes},
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_private_document(stored.storage_key)
        raise
    if previous_key and previous_key != stored.storage_key:
        delete_private_document(previous_key)
    return _to_out(_load_credential_or_404(db, cred.id))


@router.delete("/{cred_id}/document", response_model=StaffCredentialOut)
def remove_credential_document(
    cred_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffCredentialOut:
    cred = _load_credential_or_404(db, cred_id, for_update=True)
    if cred.staff_id != current_user.id and current_user.role != StaffRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the credential owner or an administrator can delete source evidence.",
        )
    if cred.verification_status not in {
        CredentialStatus.PENDING,
        CredentialStatus.REJECTED,
        CredentialStatus.EXPIRED,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Documents can only be deleted for PENDING, REJECTED, or EXPIRED credentials.",
        )
    if not cred.source_document_storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No source document is attached to this credential.",
        )

    old_key = cred.source_document_storage_key
    cred.source_document_original_name = None
    cred.source_document_storage_key = None
    cred.source_document_content_type = None
    cred.source_document_size_bytes = None
    cred.source_document_sha256 = None

    record_audit_event(
        db,
        actor=current_user,
        action="CREDENTIAL_DOCUMENT_DELETED",
        entity_type="staff_credential",
        entity_id=cred.id,
        summary=f"Removed source evidence from credential #{cred.id} ({cred.credential_type.code}).",
    )
    db.commit()
    delete_private_document(old_key)
    return _to_out(_load_credential_or_404(db, cred.id))


@router.get("/{cred_id}/document")
def download_credential_document(
    cred_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    cred = _load_credential_or_404(db, cred_id)
    assert_can_view_staff(current_user, cred.staff)
    if not cred.source_document_storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No source document has been uploaded for this credential.",
        )
    file_path = resolve_private_document(cred.source_document_storage_key)
    return FileResponse(
        path=file_path,
        media_type=cred.source_document_content_type or "application/octet-stream",
        filename=cred.source_document_original_name or "credential-evidence",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.post("/{cred_id}/resubmit", response_model=StaffCredentialOut)
def resubmit_credential(
    cred_id: int,
    payload: StaffCredentialResubmit,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffCredentialOut:
    cred = _load_credential_or_404(db, cred_id)
    if cred.staff_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the credential owner can resubmit a credential.",
        )
    eff_status = effective_credential_status(cred)
    if eff_status not in {CredentialStatus.REJECTED, CredentialStatus.EXPIRED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only REJECTED or EXPIRED credentials can be resubmitted.",
        )

    expiry_date = payload.expiry_date
    if expiry_date is None and cred.credential_type.validity_period_days is not None:
        expiry_date = payload.issue_date + timedelta(days=cred.credential_type.validity_period_days)
    if cred.credential_type.requires_expiry_date and expiry_date is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{cred.credential_type.name} requires an expiry date.",
        )

    cred.issue_date = payload.issue_date
    cred.expiry_date = expiry_date
    cred.notes = payload.notes.strip() if payload.notes else None
    cred.submission_status = "RESUBMITTED"
    cred.verification_status = CredentialStatus.PENDING
    cred.verified_by_id = None
    cred.verified_at = None
    cred.rejection_reason = None

    record_audit_event(
        db,
        actor=current_user,
        action="CREDENTIAL_RESUBMITTED",
        entity_type="staff_credential",
        entity_id=cred.id,
        summary=f"Resubmitted {cred.credential_type.code} credential for {current_user.staff_code}.",
        details={"issue_date": payload.issue_date.isoformat()},
    )
    db.commit()
    return _to_out(_load_credential_or_404(db, cred.id))


@router.post("/{cred_id}/transition", response_model=StaffCredentialOut)
def transition_credential(
    cred_id: int,
    payload: CredentialTransitionRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffCredentialOut:
    cred = _load_credential_or_404(db, cred_id, for_update=True)
    assert_can_review_credential(current_user, cred.staff)
    transition_credential_status(
        db,
        credential=cred,
        cred_type=cred.credential_type,
        actor=current_user,
        target_status=payload.target_status,
        rejection_reason=payload.rejection_reason,
    )
    db.commit()
    return _to_out(_load_credential_or_404(db, cred.id))
