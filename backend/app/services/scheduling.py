from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    EmploymentStatus,
    LeaveRequest,
    RequestDecisionStatus,
    Shift,
    ShiftStatus,
    StaffProfile,
)
from app.services.readiness import compute_staff_readiness


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def validate_shift_assignment(
    db: Session,
    *,
    staff: StaffProfile,
    department: str,
    start_at: datetime,
    end_at: datetime,
    break_minutes: int,
    exclude_shift_id: int | None = None,
) -> str:
    """Validate shift timing, staff status, department match, leave, and overlaps.

    Returns the staff member's credential readiness status ("READY" or "ACTION_REQUIRED").
    """
    start_utc = ensure_utc(start_at)
    end_utc = ensure_utc(end_at)

    if end_utc <= start_utc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Shift end_at must be after start_at.",
        )

    duration_minutes = int((end_utc - start_utc).total_seconds() // 60)
    if duration_minutes > 24 * 60:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Shift duration cannot exceed 24 hours.",
        )
    if break_minutes < 0 or break_minutes >= duration_minutes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="break_minutes must be non-negative and less than total shift duration.",
        )

    if staff.employment_status != EmploymentStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot schedule staff member with employment status {staff.employment_status.value}.",
        )

    if staff.department.strip().casefold() != department.strip().casefold():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Shift department must match the assigned staff member's department.",
        )

    overlap_stmt = select(Shift).where(
        Shift.staff_id == staff.id,
        Shift.status != ShiftStatus.CANCELLED,
        Shift.start_at < end_utc,
        Shift.end_at > start_utc,
    )
    if exclude_shift_id is not None:
        overlap_stmt = overlap_stmt.where(Shift.id != exclude_shift_id)
    overlapping_shift = db.scalar(overlap_stmt)
    if overlapping_shift is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Overlapping shift detected (#{overlapping_shift.id}).",
        )

    shift_start_date = start_utc.date()
    shift_end_date = end_utc.date()
    overlapping_leave = db.scalar(
        select(LeaveRequest).where(
            LeaveRequest.staff_id == staff.id,
            LeaveRequest.status == RequestDecisionStatus.APPROVED,
            LeaveRequest.start_date <= shift_end_date,
            LeaveRequest.end_date >= shift_start_date,
        )
    )
    if overlapping_leave is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Staff member has approved leave (#{overlapping_leave.id}) overlapping this shift.",
        )

    readiness = compute_staff_readiness(db, staff)
    return readiness.overall_status
