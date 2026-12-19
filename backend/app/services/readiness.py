from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CredentialStatus, CredentialType, StaffCredential, StaffProfile
from app.schemas import ReadinessItemOut, StaffReadinessOut
from app.services.lifecycle import effective_credential_status, server_today


def _pick_latest_credential(creds: list[StaffCredential]) -> StaffCredential | None:
    if not creds:
        return None
    return max(creds, key=lambda c: (c.updated_at or c.created_at, c.id))


def compute_staff_readiness(
    db: Session,
    staff: StaffProfile,
    *,
    as_of_date: date | None = None,
) -> StaffReadinessOut:
    check_date = as_of_date or server_today()
    active_types = db.scalars(
        select(CredentialType)
        .where(CredentialType.is_active.is_(True))
        .order_by(CredentialType.category, CredentialType.name)
    ).all()

    staff_creds = db.scalars(
        select(StaffCredential).where(StaffCredential.staff_id == staff.id)
    ).all()

    creds_by_type: dict[int, list[StaffCredential]] = {}
    for cred in staff_creds:
        creds_by_type.setdefault(cred.credential_type_id, []).append(cred)

    items: list[ReadinessItemOut] = []
    attention_items: list[ReadinessItemOut] = []

    verified_required_count = 0
    total_required_count = 0
    pending_count = 0
    rejected_count = 0
    expired_count = 0
    missing_count = 0

    for ctype in active_types:
        if ctype.is_required_for_readiness:
            total_required_count += 1

        latest = _pick_latest_credential(creds_by_type.get(ctype.id, []))
        if latest is None:
            state = "MISSING"
            needs_attention = ctype.is_required_for_readiness
            reason = (
                "No submission recorded yet; evidence required before readiness can be confirmed."
                if ctype.is_required_for_readiness
                else "Optional credential has not been submitted."
            )
            if ctype.is_required_for_readiness:
                missing_count += 1
            item = ReadinessItemOut(
                credential_type_id=ctype.id,
                credential_type_code=ctype.code,
                credential_type_name=ctype.name,
                category=ctype.category,
                is_required=ctype.is_required_for_readiness,
                requires_verification=ctype.requires_verification,
                state=state,
                needs_attention=needs_attention,
                reason=reason,
            )
        else:
            eff_status = effective_credential_status(latest, check_date)
            has_doc = bool(latest.source_document_storage_key)

            if eff_status == CredentialStatus.VERIFIED:
                if ctype.requires_verification and not has_doc:
                    state = "PENDING"
                    needs_attention = True
                    reason = "Evidence document is missing; cannot treat as ready."
                    pending_count += 1
                else:
                    state = "VERIFIED"
                    needs_attention = False
                    reason = (
                        f"Verified and valid through {latest.expiry_date.isoformat()}."
                        if latest.expiry_date
                        else "Verified with no expiry date."
                    )
                    if ctype.is_required_for_readiness:
                        verified_required_count += 1
            elif eff_status == CredentialStatus.EXPIRED:
                state = "EXPIRED"
                needs_attention = True
                reason = (
                    f"Expired on {latest.expiry_date.isoformat()} (evaluated as of {check_date.isoformat()})."
                    if latest.expiry_date
                    else "Credential has expired and requires renewal."
                )
                expired_count += 1
            elif eff_status == CredentialStatus.REJECTED:
                state = "REJECTED"
                needs_attention = True
                reason = f"Rejected: {latest.rejection_reason or 'Resubmission required.'}"
                rejected_count += 1
            elif eff_status == CredentialStatus.UNDER_REVIEW:
                state = "UNDER_REVIEW"
                needs_attention = True
                reason = (
                    "Currently under manager review."
                    if has_doc or not ctype.requires_verification
                    else "Under review, but supporting evidence document is still missing."
                )
                pending_count += 1
            else:
                state = "PENDING"
                needs_attention = True
                reason = (
                    "Submitted and awaiting manager review."
                    if has_doc or not ctype.requires_verification
                    else "Submitted without supporting evidence document; upload required."
                )
                pending_count += 1

            item = ReadinessItemOut(
                credential_type_id=ctype.id,
                credential_type_code=ctype.code,
                credential_type_name=ctype.name,
                category=ctype.category,
                is_required=ctype.is_required_for_readiness,
                requires_verification=ctype.requires_verification,
                state=state,
                needs_attention=needs_attention,
                reason=reason,
                credential_id=latest.id,
                expiry_date=latest.expiry_date,
            )

        items.append(item)
        if item.needs_attention:
            attention_items.append(item)

    overall_ready = (
        total_required_count > 0
        and verified_required_count == total_required_count
        and len([i for i in attention_items if i.is_required]) == 0
    )

    return StaffReadinessOut(
        staff_id=staff.id,
        staff_code=staff.staff_code,
        full_name=staff.full_name,
        department=staff.department,
        overall_status="READY" if overall_ready else "ACTION_REQUIRED",
        as_of_date=check_date,
        verified_required_count=verified_required_count,
        total_required_count=total_required_count,
        pending_count=pending_count,
        rejected_count=rejected_count,
        expired_count=expired_count,
        missing_count=missing_count,
        items=items,
        attention_items=attention_items,
    )
