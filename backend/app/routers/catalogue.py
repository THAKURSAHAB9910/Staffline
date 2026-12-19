from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CredentialType, StaffProfile, StaffRole
from app.schemas import CredentialTypeCreate, CredentialTypeOut, CredentialTypeUpdate
from app.security import get_current_user, require_roles
from app.services.audit import record_audit_event

router = APIRouter(prefix="/api/catalogue", tags=["Credential Catalogue"])


@router.get("", response_model=list[CredentialTypeOut])
def list_credential_types(
    include_inactive: bool = Query(default=False),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CredentialTypeOut]:
    stmt = select(CredentialType).order_by(CredentialType.category, CredentialType.name)
    if not (include_inactive and current_user.role == StaffRole.ADMIN):
        stmt = stmt.where(CredentialType.is_active.is_(True))
    rows = db.scalars(stmt).all()
    return [CredentialTypeOut.model_validate(row) for row in rows]


@router.post("", response_model=CredentialTypeOut, status_code=status.HTTP_201_CREATED)
def create_credential_type(
    payload: CredentialTypeCreate,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> CredentialTypeOut:
    ctype = CredentialType(**payload.model_dump())
    db.add(ctype)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A credential type with this code or name already exists.",
        ) from exc

    record_audit_event(
        db,
        actor=current_user,
        action="CATALOGUE_CREATED",
        entity_type="credential_type",
        entity_id=ctype.id,
        summary=f"Created credential type {ctype.code} ({ctype.name}).",
        details={"category": ctype.category, "requires_verification": ctype.requires_verification},
    )
    db.commit()
    db.refresh(ctype)
    return CredentialTypeOut.model_validate(ctype)


@router.patch("/{type_id}", response_model=CredentialTypeOut)
def update_credential_type(
    type_id: int,
    payload: CredentialTypeUpdate,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> CredentialTypeOut:
    ctype = db.get(CredentialType, type_id)
    if ctype is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Credential type not found."
        )

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(ctype, field, value)

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Credential type update conflicts with an existing code or name.",
        ) from exc

    record_audit_event(
        db,
        actor=current_user,
        action="CATALOGUE_UPDATED",
        entity_type="credential_type",
        entity_id=ctype.id,
        summary=f"Updated credential type {ctype.code} ({ctype.name}).",
        details={"updated_fields": sorted(updates.keys())},
    )
    db.commit()
    db.refresh(ctype)
    return CredentialTypeOut.model_validate(ctype)
