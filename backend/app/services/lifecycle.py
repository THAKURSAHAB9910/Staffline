from datetime import UTC, date, datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import CredentialStatus, CredentialType, StaffCredential, StaffProfile
from app.services.audit import record_audit_event

ALLOWED_REVIEW_TRANSITIONS: dict[CredentialStatus, set[CredentialStatus]] = {
    CredentialStatus.PENDING: {CredentialStatus.UNDER_REVIEW},
    CredentialStatus.UNDER_REVIEW: {CredentialStatus.VERIFIED, CredentialStatus.REJECTED},
}


def server_today() -> date:
    return datetime.now(UTC).date()


def effective_credential_status(
    credential: StaffCredential, as_of_date: date | None = None
) -> CredentialStatus:
    check_date = as_of_date or server_today()
    if (
        credential.verification_status == CredentialStatus.VERIFIED
        and credential.expiry_date is not None
        and credential.expiry_date < check_date
    ):
        return CredentialStatus.EXPIRED
    return credential.verification_status


def transition_credential_status(
    db: Session,
    *,
    credential: StaffCredential,
    cred_type: CredentialType,
    actor: StaffProfile,
    target_status: CredentialStatus,
    rejection_reason: str | None = None,
    as_of_date: date | None = None,
) -> StaffCredential:
    check_date = as_of_date or server_today()
    current_effective = effective_credential_status(credential, check_date)

    if (
        current_effective == CredentialStatus.EXPIRED
        and credential.verification_status == CredentialStatus.VERIFIED
    ):
        credential.verification_status = CredentialStatus.EXPIRED

    allowed = ALLOWED_REVIEW_TRANSITIONS.get(credential.verification_status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Invalid credential state transition from {credential.verification_status.value} "
                f"to {target_status.value}."
            ),
        )

    if target_status == CredentialStatus.VERIFIED:
        if cred_type.requires_verification and not credential.source_document_storage_key:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Cannot verify a credential that requires verification without uploaded evidence.",
            )
        if credential.expiry_date is not None and credential.expiry_date < check_date:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Cannot verify a credential whose expiry date is already in the past.",
            )
        credential.verification_status = CredentialStatus.VERIFIED
        credential.verified_by_id = actor.id
        credential.verified_at = datetime.now(UTC)
        credential.rejection_reason = None
        action = "CREDENTIAL_VERIFIED"
        summary = f"Verified credential {cred_type.code} for staff #{credential.staff_id}."
    elif target_status == CredentialStatus.REJECTED:
        cleaned_reason = (rejection_reason or "").strip()
        if len(cleaned_reason) < 10:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="rejection_reason must be at least 10 characters when rejecting a credential.",
            )
        credential.verification_status = CredentialStatus.REJECTED
        credential.verified_by_id = actor.id
        credential.verified_at = datetime.now(UTC)
        credential.rejection_reason = cleaned_reason
        action = "CREDENTIAL_REJECTED"
        summary = f"Rejected credential {cred_type.code} for staff #{credential.staff_id}."
    elif target_status == CredentialStatus.UNDER_REVIEW:
        credential.verification_status = CredentialStatus.UNDER_REVIEW
        action = "CREDENTIAL_REVIEW_STARTED"
        summary = f"Started review of credential {cred_type.code} for staff #{credential.staff_id}."
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Unsupported target status: {target_status.value}.",
        )

    record_audit_event(
        db,
        actor=actor,
        action=action,
        entity_type="staff_credential",
        entity_id=credential.id,
        summary=summary,
        details={
            "staff_id": credential.staff_id,
            "credential_type_id": credential.credential_type_id,
            "new_status": credential.verification_status.value,
            "rejection_reason": credential.rejection_reason,
        },
    )
    return credential
