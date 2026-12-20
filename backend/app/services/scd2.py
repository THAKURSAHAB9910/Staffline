import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DimStaffHistory, StaffProfile


def compute_staff_attribute_hash(staff: StaffProfile) -> str:
    payload = {
        "staff_code": staff.staff_code,
        "full_name": staff.full_name,
        "work_email": staff.work_email,
        "department": staff.department,
        "job_role": staff.job_role,
        "employment_status": staff.employment_status.value,
        "role": staff.role.value,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def sync_staff_scd2(
    db: Session,
    staff: StaffProfile,
    *,
    effective_at: datetime | None = None,
) -> DimStaffHistory:
    now = effective_at or datetime.now(UTC)
    new_hash = compute_staff_attribute_hash(staff)

    stmt = select(DimStaffHistory).where(
        DimStaffHistory.staff_id == staff.id,
        DimStaffHistory.is_current.is_(True),
    )
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=DimStaffHistory)
    current = db.scalar(stmt)

    if current is not None and current.record_hash == new_hash:
        return current

    if current is not None:
        current.effective_to = now
        current.is_current = False
        db.flush()

    new_row = DimStaffHistory(
        staff_id=staff.id,
        staff_code=staff.staff_code,
        full_name=staff.full_name,
        work_email=staff.work_email,
        department=staff.department,
        job_role=staff.job_role,
        employment_status=staff.employment_status.value,
        role=staff.role.value,
        record_hash=new_hash,
        effective_from=now,
        effective_to=None,
        is_current=True,
    )
    db.add(new_row)
    db.flush()
    return new_row


def backfill_all_staff_scd2(db: Session) -> int:
    staff_rows = list(db.scalars(select(StaffProfile).order_by(StaffProfile.id)).all())
    created_or_updated = 0
    for staff in staff_rows:
        existing = db.scalar(
            select(DimStaffHistory).where(
                DimStaffHistory.staff_id == staff.id,
                DimStaffHistory.is_current.is_(True),
            )
        )
        new_hash = compute_staff_attribute_hash(staff)
        if existing is None or existing.record_hash != new_hash:
            sync_staff_scd2(db, staff, effective_at=staff.updated_at or staff.created_at)
            created_or_updated += 1
    return created_or_updated


def reconstruct_staff_as_of(
    db: Session,
    *,
    as_of: datetime,
    department: str | None = None,
) -> list[DimStaffHistory]:
    stmt = (
        select(DimStaffHistory)
        .where(
            DimStaffHistory.effective_from <= as_of,
            (DimStaffHistory.effective_to.is_(None)) | (DimStaffHistory.effective_to > as_of),
        )
        .order_by(DimStaffHistory.department, DimStaffHistory.full_name)
    )
    if department:
        stmt = stmt.where(DimStaffHistory.department == department)
    return list(db.scalars(stmt).all())
