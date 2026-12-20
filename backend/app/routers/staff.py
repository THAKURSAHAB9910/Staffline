from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StaffProfile, StaffRole
from app.schemas import StaffCreate, StaffReadinessOut, StaffSummary, StaffUpdate
from app.security import assert_can_view_staff, get_current_user, hash_password, require_roles
from app.services.audit import record_audit_event
from app.services.readiness import compute_staff_readiness
from app.services.scd2 import sync_staff_scd2

router = APIRouter(prefix="/api/staff", tags=["Staff"])


@router.get("", response_model=list[StaffSummary])
def list_staff(
    department: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StaffSummary]:
    stmt = select(StaffProfile).order_by(StaffProfile.department, StaffProfile.full_name)

    if current_user.role == StaffRole.STAFF:
        stmt = stmt.where(StaffProfile.id == current_user.id)
    elif current_user.role == StaffRole.MANAGER:
        stmt = stmt.where(StaffProfile.department == current_user.department)

    if department:
        stmt = stmt.where(StaffProfile.department == department)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            StaffProfile.full_name.ilike(pattern)
            | StaffProfile.staff_code.ilike(pattern)
            | StaffProfile.work_email.ilike(pattern)
        )

    rows = db.scalars(stmt).all()
    return [StaffSummary.model_validate(row) for row in rows]


@router.post("", response_model=StaffSummary, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreate,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> StaffSummary:
    staff = StaffProfile(
        staff_code=payload.staff_code.strip().upper(),
        full_name=payload.full_name.strip(),
        work_email=payload.work_email,
        department=payload.department.strip(),
        job_role=payload.job_role.strip(),
        employment_status=payload.employment_status,
        role=payload.role,
        password_hash=hash_password(payload.password),
    )
    db.add(staff)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A staff profile with this staff_code or work_email already exists.",
        ) from exc

    sync_staff_scd2(db, staff)
    record_audit_event(
        db,
        actor=current_user,
        action="STAFF_CREATED",
        entity_type="staff_profile",
        entity_id=staff.id,
        summary=f"Created staff profile {staff.staff_code} ({staff.full_name}).",
        details={"department": staff.department, "role": staff.role.value},
    )
    db.commit()
    db.refresh(staff)
    return StaffSummary.model_validate(staff)


@router.get("/{staff_id}", response_model=StaffSummary)
def get_staff_profile(
    staff_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffSummary:
    target = db.get(StaffProfile, staff_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )
    assert_can_view_staff(current_user, target)
    return StaffSummary.model_validate(target)


@router.get("/{staff_id}/readiness", response_model=StaffReadinessOut)
def get_staff_readiness(
    staff_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffReadinessOut:
    target = db.get(StaffProfile, staff_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )
    assert_can_view_staff(current_user, target)
    return compute_staff_readiness(db, target)


@router.patch("/{staff_id}", response_model=StaffSummary)
def update_staff_profile(
    staff_id: int,
    payload: StaffUpdate,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> StaffSummary:
    target = db.get(StaffProfile, staff_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )
    changes: dict[str, str] = {}
    if payload.full_name is not None and payload.full_name.strip() != target.full_name:
        target.full_name = payload.full_name.strip()
        changes["full_name"] = target.full_name
    if payload.department is not None and payload.department.strip() != target.department:
        target.department = payload.department.strip()
        changes["department"] = target.department
    if payload.job_role is not None and payload.job_role.strip() != target.job_role:
        target.job_role = payload.job_role.strip()
        changes["job_role"] = target.job_role
    if (
        payload.employment_status is not None
        and payload.employment_status != target.employment_status
    ):
        target.employment_status = payload.employment_status
        changes["employment_status"] = target.employment_status.value
    if payload.role is not None and payload.role != target.role:
        target.role = payload.role
        changes["role"] = target.role.value

    if changes:
        db.flush()
        sync_staff_scd2(db, target)
        record_audit_event(
            db,
            actor=current_user,
            action="STAFF_UPDATED",
            entity_type="staff_profile",
            entity_id=target.id,
            summary=f"Updated staff profile {target.staff_code} ({', '.join(changes.keys())}).",
            details=changes,
        )
        db.commit()
        db.refresh(target)
    return StaffSummary.model_validate(target)
