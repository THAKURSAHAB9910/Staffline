from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    RequestDecisionStatus,
    Shift,
    ShiftChangeRequest,
    ShiftStatus,
    StaffProfile,
    StaffRole,
)
from app.schemas import (
    ApprovalDecisionRequest,
    ShiftChangeCreate,
    ShiftChangeOut,
    ShiftCreate,
    ShiftOut,
    ShiftUpdate,
)
from app.security import assert_can_review_credential, assert_can_view_staff, get_current_user
from app.services.audit import record_audit_event
from app.services.notifications import create_notification, notify_department_managers
from app.services.readiness import compute_staff_readiness
from app.services.scheduling import ensure_utc, validate_shift_assignment

router = APIRouter(prefix="/api/schedules", tags=["Workforce Scheduling"])


def _shift_to_out(db: Session, shift: Shift, readiness_cache: dict[int, str]) -> ShiftOut:
    if shift.staff_id not in readiness_cache:
        readiness_cache[shift.staff_id] = compute_staff_readiness(db, shift.staff).overall_status
    start_utc = ensure_utc(shift.start_at)
    end_utc = ensure_utc(shift.end_at)
    total_mins = int((end_utc - start_utc).total_seconds() // 60)
    scheduled_mins = max(0, total_mins - shift.break_minutes)
    return ShiftOut(
        id=shift.id,
        staff_id=shift.staff_id,
        staff_code=shift.staff.staff_code,
        staff_name=shift.staff.full_name,
        department=shift.department,
        role_title=shift.role_title,
        shift_date=shift.shift_date,
        start_at=start_utc,
        end_at=end_utc,
        break_minutes=shift.break_minutes,
        scheduled_minutes=scheduled_mins,
        status=shift.status,
        credential_readiness=readiness_cache[shift.staff_id],
        notes=shift.notes,
        created_at=shift.created_at,
        updated_at=shift.updated_at,
    )


def _change_to_out(req: ShiftChangeRequest) -> ShiftChangeOut:
    return ShiftChangeOut(
        id=req.id,
        shift_id=req.shift_id,
        shift_date=req.shift.shift_date,
        shift_start_at=ensure_utc(req.shift.start_at),
        shift_end_at=ensure_utc(req.shift.end_at),
        department=req.shift.department,
        requester_id=req.requester_id,
        requester_name=req.requester.full_name,
        proposed_replacement_id=req.proposed_replacement_id,
        proposed_replacement_name=req.proposed_replacement.full_name
        if req.proposed_replacement
        else None,
        reason=req.reason,
        status=req.status,
        reviewed_by_id=req.reviewed_by_id,
        reviewed_by_name=req.reviewed_by.full_name if req.reviewed_by else None,
        reviewed_at=req.reviewed_at,
        review_reason=req.review_reason,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.get("/shifts", response_model=list[ShiftOut])
def list_shifts(
    department: str | None = Query(default=None),
    staff_id: int | None = Query(default=None),
    status_filter: ShiftStatus | None = Query(default=None, alias="status"),
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ShiftOut]:
    stmt = (
        select(Shift)
        .options(joinedload(Shift.staff))
        .order_by(Shift.start_at.asc(), Shift.id.asc())
    )
    if current_user.role == StaffRole.STAFF:
        stmt = stmt.where(Shift.staff_id == current_user.id)
    elif current_user.role == StaffRole.MANAGER:
        stmt = stmt.where(Shift.department == current_user.department)

    if department and current_user.role == StaffRole.ADMIN:
        stmt = stmt.where(Shift.department == department)
    if staff_id is not None:
        target = db.get(StaffProfile, staff_id)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
            )
        assert_can_view_staff(current_user, target)
        stmt = stmt.where(Shift.staff_id == staff_id)
    if status_filter is not None:
        stmt = stmt.where(Shift.status == status_filter)
    if from_date is not None:
        stmt = stmt.where(Shift.shift_date >= from_date)
    if to_date is not None:
        stmt = stmt.where(Shift.shift_date <= to_date)

    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    cache: dict[int, str] = {}
    return [_shift_to_out(db, row, cache) for row in rows]


@router.post("/shifts", response_model=ShiftOut, status_code=status.HTTP_201_CREATED)
def create_shift(
    payload: ShiftCreate,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftOut:
    if current_user.role == StaffRole.STAFF:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only managers and administrators can schedule shifts.",
        )
    if (
        current_user.role == StaffRole.MANAGER
        and current_user.department.strip().casefold() != payload.department.strip().casefold()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Managers can only schedule shifts in their own department.",
        )

    staff = db.get(StaffProfile, payload.staff_id)
    if staff is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )

    readiness_status = validate_shift_assignment(
        db,
        staff=staff,
        department=payload.department,
        start_at=payload.start_at,
        end_at=payload.end_at,
        break_minutes=payload.break_minutes,
    )

    start_utc = ensure_utc(payload.start_at)
    end_utc = ensure_utc(payload.end_at)
    shift = Shift(
        staff_id=staff.id,
        department=staff.department,
        role_title=payload.role_title.strip(),
        shift_date=start_utc.date(),
        start_at=start_utc,
        end_at=end_utc,
        break_minutes=payload.break_minutes,
        status=ShiftStatus.SCHEDULED,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_id=current_user.id,
    )
    db.add(shift)
    db.flush()

    record_audit_event(
        db,
        actor=current_user,
        action="SHIFT_CREATED",
        entity_type="shift",
        entity_id=shift.id,
        summary=f"Scheduled shift #{shift.id} for {staff.staff_code} on {shift.shift_date.isoformat()}.",
        details={
            "staff_id": staff.id,
            "department": shift.department,
            "credential_readiness": readiness_status,
        },
    )
    create_notification(
        db,
        recipient_id=staff.id,
        event_type="SHIFT_ASSIGNED",
        title="New shift scheduled",
        message=f"Assigned {shift.role_title} shift in {shift.department} on {shift.shift_date.isoformat()}.",
        entity_type="shift",
        entity_id=shift.id,
        dedupe_key=f"shift-assigned:{shift.id}:{staff.id}",
    )
    db.commit()
    loaded = db.scalar(select(Shift).options(joinedload(Shift.staff)).where(Shift.id == shift.id))
    return _shift_to_out(db, loaded, {staff.id: readiness_status})


@router.get("/shifts/{shift_id}", response_model=ShiftOut)
def get_shift(
    shift_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftOut:
    shift = db.scalar(select(Shift).options(joinedload(Shift.staff)).where(Shift.id == shift_id))
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    assert_can_view_staff(current_user, shift.staff)
    return _shift_to_out(db, shift, {})


@router.patch("/shifts/{shift_id}", response_model=ShiftOut)
def update_shift(
    shift_id: int,
    payload: ShiftUpdate,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftOut:
    if current_user.role == StaffRole.STAFF:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only managers and administrators can modify shifts.",
        )

    stmt = select(Shift).where(Shift.id == shift_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=Shift)
    shift = db.scalar(stmt)
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if (
        current_user.role == StaffRole.MANAGER
        and current_user.department.strip().casefold() != shift.department.strip().casefold()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Managers can only update shifts in their own department.",
        )
    if shift.status == ShiftStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cancelled shifts cannot be modified.",
        )

    target_staff = db.get(StaffProfile, payload.staff_id or shift.staff_id)
    if target_staff is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )

    new_start = payload.start_at or shift.start_at
    new_end = payload.end_at or shift.end_at
    new_break = payload.break_minutes if payload.break_minutes is not None else shift.break_minutes

    readiness_status = validate_shift_assignment(
        db,
        staff=target_staff,
        department=shift.department,
        start_at=new_start,
        end_at=new_end,
        break_minutes=new_break,
        exclude_shift_id=shift.id,
    )

    shift.staff_id = target_staff.id
    if payload.role_title is not None:
        shift.role_title = payload.role_title.strip()
    shift.start_at = ensure_utc(new_start)
    shift.end_at = ensure_utc(new_end)
    shift.shift_date = shift.start_at.date()
    shift.break_minutes = new_break
    if payload.notes is not None:
        shift.notes = payload.notes.strip() or None

    record_audit_event(
        db,
        actor=current_user,
        action="SHIFT_UPDATED",
        entity_type="shift",
        entity_id=shift.id,
        summary=f"Updated shift #{shift.id} for {target_staff.staff_code}.",
    )
    create_notification(
        db,
        recipient_id=target_staff.id,
        event_type="SHIFT_UPDATED",
        title="Shift schedule updated",
        message=f"Your {shift.role_title} shift #{shift.id} on {shift.shift_date.isoformat()} was updated.",
        entity_type="shift",
        entity_id=shift.id,
    )
    db.commit()
    loaded = db.scalar(select(Shift).options(joinedload(Shift.staff)).where(Shift.id == shift.id))
    return _shift_to_out(db, loaded, {target_staff.id: readiness_status})


@router.post("/shifts/{shift_id}/cancel", response_model=ShiftOut)
def cancel_shift(
    shift_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftOut:
    if current_user.role == StaffRole.STAFF:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only managers and administrators can cancel shifts.",
        )

    stmt = select(Shift).where(Shift.id == shift_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=Shift)
    shift = db.scalar(stmt)
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if (
        current_user.role == StaffRole.MANAGER
        and current_user.department.strip().casefold() != shift.department.strip().casefold()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Managers can only cancel shifts in their own department.",
        )
    if shift.status == ShiftStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Shift is already cancelled.",
        )

    shift.status = ShiftStatus.CANCELLED
    record_audit_event(
        db,
        actor=current_user,
        action="SHIFT_CANCELLED",
        entity_type="shift",
        entity_id=shift.id,
        summary=f"Cancelled shift #{shift.id} on {shift.shift_date.isoformat()}.",
    )
    create_notification(
        db,
        recipient_id=shift.staff_id,
        event_type="SHIFT_CANCELLED",
        title="Shift cancelled",
        message=f"Your shift #{shift.id} on {shift.shift_date.isoformat()} was cancelled.",
        entity_type="shift",
        entity_id=shift.id,
        dedupe_key=f"shift-cancelled:{shift.id}",
    )
    db.commit()
    loaded = db.scalar(select(Shift).options(joinedload(Shift.staff)).where(Shift.id == shift.id))
    return _shift_to_out(db, loaded, {})


@router.get("/shift-changes", response_model=list[ShiftChangeOut])
def list_shift_changes(
    status_filter: RequestDecisionStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ShiftChangeOut]:
    stmt = (
        select(ShiftChangeRequest)
        .join(ShiftChangeRequest.shift)
        .options(
            joinedload(ShiftChangeRequest.shift),
            joinedload(ShiftChangeRequest.requester),
            joinedload(ShiftChangeRequest.proposed_replacement),
            joinedload(ShiftChangeRequest.reviewed_by),
        )
        .order_by(ShiftChangeRequest.created_at.desc(), ShiftChangeRequest.id.desc())
    )
    if current_user.role == StaffRole.STAFF:
        stmt = stmt.where(
            (ShiftChangeRequest.requester_id == current_user.id)
            | (ShiftChangeRequest.proposed_replacement_id == current_user.id)
        )
    elif current_user.role == StaffRole.MANAGER:
        stmt = stmt.where(Shift.department == current_user.department)

    if status_filter is not None:
        stmt = stmt.where(ShiftChangeRequest.status == status_filter)

    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    return [_change_to_out(row) for row in rows]


@router.post("/shift-changes", response_model=ShiftChangeOut, status_code=status.HTTP_201_CREATED)
def create_shift_change(
    payload: ShiftChangeCreate,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftChangeOut:
    shift = db.scalar(
        select(Shift).options(joinedload(Shift.staff)).where(Shift.id == payload.shift_id)
    )
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if shift.staff_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only request a change for your own assigned shift.",
        )
    if shift.status != ShiftStatus.SCHEDULED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only SCHEDULED shifts can have change requests.",
        )

    if payload.proposed_replacement_id is not None:
        if payload.proposed_replacement_id == current_user.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Cannot propose yourself as replacement.",
            )
        replacement = db.get(StaffProfile, payload.proposed_replacement_id)
        if replacement is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Proposed replacement staff profile not found.",
            )
        validate_shift_assignment(
            db,
            staff=replacement,
            department=shift.department,
            start_at=shift.start_at,
            end_at=shift.end_at,
            break_minutes=shift.break_minutes,
            exclude_shift_id=shift.id,
        )

    req = ShiftChangeRequest(
        shift_id=shift.id,
        requester_id=current_user.id,
        proposed_replacement_id=payload.proposed_replacement_id,
        reason=payload.reason.strip(),
        status=RequestDecisionStatus.PENDING,
    )
    db.add(req)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending shift-change request already exists for this shift.",
        ) from exc

    record_audit_event(
        db,
        actor=current_user,
        action="SHIFT_CHANGE_REQUESTED",
        entity_type="shift_change_request",
        entity_id=req.id,
        summary=f"Requested shift change #{req.id} for shift #{shift.id}.",
    )
    notify_department_managers(
        db,
        department=shift.department,
        exclude_staff_id=current_user.id,
        event_type="SHIFT_CHANGE_REQUESTED",
        title="New shift-change request",
        message=f"{current_user.full_name} requested a change for shift #{shift.id} ({shift.shift_date.isoformat()}).",
        entity_type="shift_change_request",
        entity_id=req.id,
        dedupe_prefix=f"shift-change-req:{req.id}",
    )
    db.commit()
    loaded = db.scalar(
        select(ShiftChangeRequest)
        .options(
            joinedload(ShiftChangeRequest.shift),
            joinedload(ShiftChangeRequest.requester),
            joinedload(ShiftChangeRequest.proposed_replacement),
            joinedload(ShiftChangeRequest.reviewed_by),
        )
        .where(ShiftChangeRequest.id == req.id)
    )
    return _change_to_out(loaded)


@router.post("/shift-changes/{request_id}/decision", response_model=ShiftChangeOut)
def decide_shift_change(
    request_id: int,
    payload: ApprovalDecisionRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftChangeOut:
    stmt = select(ShiftChangeRequest).where(ShiftChangeRequest.id == request_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=ShiftChangeRequest)
    req = db.scalar(stmt)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Shift-change request not found."
        )

    requester = db.get(StaffProfile, req.requester_id)
    assert_can_review_credential(current_user, requester)

    if req.status != RequestDecisionStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Shift-change request is already {req.status.value}.",
        )

    shift_stmt = select(Shift).where(Shift.id == req.shift_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        shift_stmt = shift_stmt.with_for_update(of=Shift)
    shift = db.scalar(shift_stmt)
    if shift is None or shift.status != ShiftStatus.SCHEDULED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Underlying shift is no longer SCHEDULED.",
        )

    now = datetime.now(UTC)
    if payload.decision == "APPROVED":
        if req.proposed_replacement_id is not None:
            replacement = db.get(StaffProfile, req.proposed_replacement_id)
            if replacement is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Proposed replacement staff no longer exists.",
                )
            validate_shift_assignment(
                db,
                staff=replacement,
                department=shift.department,
                start_at=shift.start_at,
                end_at=shift.end_at,
                break_minutes=shift.break_minutes,
                exclude_shift_id=shift.id,
            )
            shift.staff_id = replacement.id
            create_notification(
                db,
                recipient_id=replacement.id,
                event_type="SHIFT_ASSIGNED",
                title="Shift change approved — assigned",
                message=f"You have been assigned shift #{shift.id} on {shift.shift_date.isoformat()}.",
                entity_type="shift",
                entity_id=shift.id,
                dedupe_key=f"shift-change-approved-rep:{req.id}",
            )
        else:
            shift.status = ShiftStatus.CANCELLED
        req.status = RequestDecisionStatus.APPROVED
        action = "SHIFT_CHANGE_APPROVED"
    else:
        req.status = RequestDecisionStatus.REJECTED
        action = "SHIFT_CHANGE_REJECTED"

    req.reviewed_by_id = current_user.id
    req.reviewed_at = now
    req.review_reason = payload.review_reason.strip() if payload.review_reason else None

    record_audit_event(
        db,
        actor=current_user,
        action=action,
        entity_type="shift_change_request",
        entity_id=req.id,
        summary=f"{action} for shift #{shift.id} (request #{req.id}).",
        details={"shift_id": shift.id, "decision": req.status.value},
    )
    create_notification(
        db,
        recipient_id=req.requester_id,
        event_type=action,
        title=f"Shift-change request {req.status.value.lower()}",
        message=f"Your change request for shift #{shift.id} was {req.status.value.lower()}.",
        entity_type="shift_change_request",
        entity_id=req.id,
        dedupe_key=f"shift-change-decided:{req.id}",
    )
    db.commit()
    loaded = db.scalar(
        select(ShiftChangeRequest)
        .options(
            joinedload(ShiftChangeRequest.shift),
            joinedload(ShiftChangeRequest.requester),
            joinedload(ShiftChangeRequest.proposed_replacement),
            joinedload(ShiftChangeRequest.reviewed_by),
        )
        .where(ShiftChangeRequest.id == req.id)
    )
    return _change_to_out(loaded)


@router.post("/shift-changes/{request_id}/cancel", response_model=ShiftChangeOut)
def cancel_shift_change(
    request_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShiftChangeOut:
    req = db.get(ShiftChangeRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Shift-change request not found."
        )
    if req.requester_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester can cancel a shift-change request.",
        )
    if req.status != RequestDecisionStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only PENDING requests can be cancelled.",
        )
    req.status = RequestDecisionStatus.CANCELLED
    record_audit_event(
        db,
        actor=current_user,
        action="SHIFT_CHANGE_CANCELLED",
        entity_type="shift_change_request",
        entity_id=req.id,
        summary=f"Cancelled shift-change request #{req.id}.",
    )
    db.commit()
    loaded = db.scalar(
        select(ShiftChangeRequest)
        .options(
            joinedload(ShiftChangeRequest.shift),
            joinedload(ShiftChangeRequest.requester),
            joinedload(ShiftChangeRequest.proposed_replacement),
            joinedload(ShiftChangeRequest.reviewed_by),
        )
        .where(ShiftChangeRequest.id == req.id)
    )
    return _change_to_out(loaded)
