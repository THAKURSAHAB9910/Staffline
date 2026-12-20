from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    Shift,
    ShiftStatus,
    StaffProfile,
    StaffRole,
    Timesheet,
    TimesheetStatus,
)
from app.schemas import (
    ApprovalDecisionRequest,
    TimesheetOut,
    TimesheetResubmit,
    TimesheetSubmit,
)
from app.security import assert_can_review_credential, assert_can_view_staff, get_current_user
from app.services.audit import record_audit_event
from app.services.notifications import create_notification, notify_department_managers
from app.services.scheduling import ensure_utc

router = APIRouter(prefix="/api/timesheets", tags=["Timesheets"])


def _validate_timesheet_window(
    db: Session,
    *,
    staff_id: int,
    actual_start_at: datetime,
    actual_end_at: datetime,
    break_minutes: int,
    exclude_timesheet_id: int | None = None,
) -> tuple[datetime, datetime]:
    start_utc = ensure_utc(actual_start_at)
    end_utc = ensure_utc(actual_end_at)
    if end_utc <= start_utc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="actual_end_at must be after actual_start_at.",
        )
    total_mins = int((end_utc - start_utc).total_seconds() // 60)
    if total_mins > 24 * 60:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Recorded timesheet duration cannot exceed 24 hours.",
        )
    if break_minutes < 0 or break_minutes >= total_mins:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="break_minutes must be non-negative and less than total recorded duration.",
        )

    overlap_stmt = select(Timesheet).where(
        Timesheet.staff_id == staff_id,
        Timesheet.status.in_([TimesheetStatus.SUBMITTED, TimesheetStatus.APPROVED]),
        Timesheet.actual_start_at < end_utc,
        Timesheet.actual_end_at > start_utc,
    )
    if exclude_timesheet_id is not None:
        overlap_stmt = overlap_stmt.where(Timesheet.id != exclude_timesheet_id)
    overlap = db.scalar(overlap_stmt)
    if overlap is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Timesheet overlaps existing entry (#{overlap.id}).",
        )
    return start_utc, end_utc


def _timesheet_to_out(ts: Timesheet) -> TimesheetOut:
    sched_start = ensure_utc(ts.shift.start_at)
    sched_end = ensure_utc(ts.shift.end_at)
    sched_mins = max(
        0, int((sched_end - sched_start).total_seconds() // 60) - ts.shift.break_minutes
    )
    rec_start = ensure_utc(ts.actual_start_at)
    rec_end = ensure_utc(ts.actual_end_at)
    rec_mins = max(0, int((rec_end - rec_start).total_seconds() // 60) - ts.break_minutes)
    return TimesheetOut(
        id=ts.id,
        shift_id=ts.shift_id,
        staff_id=ts.staff_id,
        staff_code=ts.staff.staff_code,
        staff_name=ts.staff.full_name,
        department=ts.shift.department,
        shift_date=ts.shift.shift_date,
        scheduled_start_at=sched_start,
        scheduled_end_at=sched_end,
        scheduled_minutes=sched_mins,
        actual_start_at=rec_start,
        actual_end_at=rec_end,
        break_minutes=ts.break_minutes,
        recorded_minutes=rec_mins,
        variance_minutes=rec_mins - sched_mins,
        notes=ts.notes,
        status=ts.status,
        revision_count=ts.revision_count,
        reviewed_by_id=ts.reviewed_by_id,
        reviewed_by_name=ts.reviewed_by.full_name if ts.reviewed_by else None,
        reviewed_at=ts.reviewed_at,
        review_reason=ts.review_reason,
        created_at=ts.created_at,
        updated_at=ts.updated_at,
    )


@router.get("", response_model=list[TimesheetOut])
def list_timesheets(
    status_filter: TimesheetStatus | None = Query(default=None, alias="status"),
    staff_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TimesheetOut]:
    stmt = (
        select(Timesheet)
        .join(Timesheet.shift)
        .options(
            joinedload(Timesheet.shift),
            joinedload(Timesheet.staff),
            joinedload(Timesheet.reviewed_by),
        )
        .order_by(Timesheet.created_at.desc(), Timesheet.id.desc())
    )
    if current_user.role == StaffRole.STAFF:
        stmt = stmt.where(Timesheet.staff_id == current_user.id)
    elif current_user.role == StaffRole.MANAGER:
        stmt = stmt.where(Shift.department == current_user.department)

    if staff_id is not None:
        target = db.get(StaffProfile, staff_id)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
            )
        assert_can_view_staff(current_user, target)
        stmt = stmt.where(Timesheet.staff_id == staff_id)
    if status_filter is not None:
        stmt = stmt.where(Timesheet.status == status_filter)

    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    return [_timesheet_to_out(r) for r in rows]


@router.post("", response_model=TimesheetOut, status_code=status.HTTP_201_CREATED)
def submit_timesheet(
    payload: TimesheetSubmit,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TimesheetOut:
    shift = db.get(Shift, payload.shift_id)
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if shift.staff_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only submit a timesheet for your own assigned shift.",
        )
    if shift.status == ShiftStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot submit a timesheet for a cancelled shift.",
        )

    start_utc, end_utc = _validate_timesheet_window(
        db,
        staff_id=current_user.id,
        actual_start_at=payload.actual_start_at,
        actual_end_at=payload.actual_end_at,
        break_minutes=payload.break_minutes,
    )

    ts = Timesheet(
        shift_id=shift.id,
        staff_id=current_user.id,
        actual_start_at=start_utc,
        actual_end_at=end_utc,
        break_minutes=payload.break_minutes,
        notes=payload.notes.strip() if payload.notes else None,
        status=TimesheetStatus.SUBMITTED,
        revision_count=1,
    )
    db.add(ts)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A timesheet has already been submitted for this shift.",
        ) from exc

    record_audit_event(
        db,
        actor=current_user,
        action="TIMESHEET_SUBMITTED",
        entity_type="timesheet",
        entity_id=ts.id,
        summary=f"Submitted timesheet #{ts.id} for shift #{shift.id}.",
    )
    notify_department_managers(
        db,
        department=shift.department,
        exclude_staff_id=current_user.id,
        event_type="TIMESHEET_SUBMITTED",
        title="New timesheet submitted",
        message=f"{current_user.full_name} submitted timesheet #{ts.id} for shift #{shift.id}.",
        entity_type="timesheet",
        entity_id=ts.id,
        dedupe_prefix=f"timesheet-sub:{ts.id}:v1",
    )
    db.commit()
    loaded = db.scalar(
        select(Timesheet)
        .options(
            joinedload(Timesheet.shift),
            joinedload(Timesheet.staff),
            joinedload(Timesheet.reviewed_by),
        )
        .where(Timesheet.id == ts.id)
    )
    return _timesheet_to_out(loaded)


@router.post("/{timesheet_id}/resubmit", response_model=TimesheetOut)
def resubmit_timesheet(
    timesheet_id: int,
    payload: TimesheetResubmit,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TimesheetOut:
    stmt = select(Timesheet).where(Timesheet.id == timesheet_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=Timesheet)
    ts = db.scalar(stmt)
    if ts is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timesheet not found.")
    if ts.staff_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the timesheet owner can resubmit.",
        )
    if ts.status != TimesheetStatus.REJECTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only REJECTED timesheets can be edited and resubmitted.",
        )

    start_utc, end_utc = _validate_timesheet_window(
        db,
        staff_id=current_user.id,
        actual_start_at=payload.actual_start_at,
        actual_end_at=payload.actual_end_at,
        break_minutes=payload.break_minutes,
        exclude_timesheet_id=ts.id,
    )

    ts.actual_start_at = start_utc
    ts.actual_end_at = end_utc
    ts.break_minutes = payload.break_minutes
    ts.notes = payload.notes.strip() if payload.notes else None
    ts.status = TimesheetStatus.SUBMITTED
    ts.revision_count += 1
    ts.reviewed_by_id = None
    ts.reviewed_at = None
    ts.review_reason = None

    shift = db.get(Shift, ts.shift_id)
    record_audit_event(
        db,
        actor=current_user,
        action="TIMESHEET_RESUBMITTED",
        entity_type="timesheet",
        entity_id=ts.id,
        summary=f"Resubmitted timesheet #{ts.id} (revision {ts.revision_count}).",
    )
    notify_department_managers(
        db,
        department=shift.department,
        exclude_staff_id=current_user.id,
        event_type="TIMESHEET_RESUBMITTED",
        title="Timesheet resubmitted",
        message=f"{current_user.full_name} resubmitted timesheet #{ts.id} (rev {ts.revision_count}).",
        entity_type="timesheet",
        entity_id=ts.id,
        dedupe_prefix=f"timesheet-sub:{ts.id}:v{ts.revision_count}",
    )
    db.commit()
    loaded = db.scalar(
        select(Timesheet)
        .options(
            joinedload(Timesheet.shift),
            joinedload(Timesheet.staff),
            joinedload(Timesheet.reviewed_by),
        )
        .where(Timesheet.id == ts.id)
    )
    return _timesheet_to_out(loaded)


@router.post("/{timesheet_id}/decision", response_model=TimesheetOut)
def decide_timesheet(
    timesheet_id: int,
    payload: ApprovalDecisionRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TimesheetOut:
    stmt = select(Timesheet).where(Timesheet.id == timesheet_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=Timesheet)
    ts = db.scalar(stmt)
    if ts is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timesheet not found.")

    staff = db.get(StaffProfile, ts.staff_id)
    assert_can_review_credential(current_user, staff)

    if ts.status != TimesheetStatus.SUBMITTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Timesheet is already {ts.status.value}.",
        )

    if payload.decision == "APPROVED":
        _validate_timesheet_window(
            db,
            staff_id=ts.staff_id,
            actual_start_at=ts.actual_start_at,
            actual_end_at=ts.actual_end_at,
            break_minutes=ts.break_minutes,
            exclude_timesheet_id=ts.id,
        )
        ts.status = TimesheetStatus.APPROVED
        action = "TIMESHEET_APPROVED"
    else:
        ts.status = TimesheetStatus.REJECTED
        action = "TIMESHEET_REJECTED"

    ts.reviewed_by_id = current_user.id
    ts.reviewed_at = datetime.now(UTC)
    ts.review_reason = payload.review_reason.strip() if payload.review_reason else None

    record_audit_event(
        db,
        actor=current_user,
        action=action,
        entity_type="timesheet",
        entity_id=ts.id,
        summary=f"{action} for {staff.staff_code} (timesheet #{ts.id}, rev {ts.revision_count}).",
    )
    create_notification(
        db,
        recipient_id=ts.staff_id,
        event_type=action,
        title=f"Timesheet {ts.status.value.lower()}",
        message=f"Your timesheet #{ts.id} was {ts.status.value.lower()}.",
        entity_type="timesheet",
        entity_id=ts.id,
        dedupe_key=f"timesheet-decided:{ts.id}:v{ts.revision_count}",
    )
    db.commit()
    loaded = db.scalar(
        select(Timesheet)
        .options(
            joinedload(Timesheet.shift),
            joinedload(Timesheet.staff),
            joinedload(Timesheet.reviewed_by),
        )
        .where(Timesheet.id == ts.id)
    )
    return _timesheet_to_out(loaded)
