from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    LeaveEntitlement,
    LeaveRequest,
    LeaveType,
    RequestDecisionStatus,
    Shift,
    ShiftStatus,
    StaffProfile,
    StaffRole,
)
from app.schemas import (
    ApprovalDecisionRequest,
    LeaveBalanceOut,
    LeaveEntitlementSet,
    LeaveRequestCreate,
    LeaveRequestOut,
    LeaveTypeCreate,
    LeaveTypeOut,
)
from app.security import (
    assert_can_review_credential,
    assert_can_view_staff,
    get_current_user,
    require_roles,
)
from app.services.audit import record_audit_event
from app.services.notifications import create_notification, notify_department_managers
from app.services.storage import (
    delete_private_document,
    resolve_private_document,
    save_private_document,
)

router = APIRouter(prefix="/api/leave", tags=["Leave Management"])


def _days_inclusive(start_date, end_date) -> int:
    return (end_date - start_date).days + 1


def _leave_to_out(req: LeaveRequest) -> LeaveRequestOut:
    return LeaveRequestOut(
        id=req.id,
        staff_id=req.staff_id,
        staff_code=req.staff.staff_code,
        staff_name=req.staff.full_name,
        department=req.staff.department,
        leave_type_id=req.leave_type_id,
        leave_type_code=req.leave_type.code,
        leave_type_name=req.leave_type.name,
        start_date=req.start_date,
        end_date=req.end_date,
        days_requested=_days_inclusive(req.start_date, req.end_date),
        reason=req.reason,
        status=req.status,
        has_supporting_document=bool(req.supporting_doc_storage_key),
        supporting_doc_original_name=req.supporting_doc_original_name,
        reviewed_by_id=req.reviewed_by_id,
        reviewed_by_name=req.reviewed_by.full_name if req.reviewed_by else None,
        reviewed_at=req.reviewed_at,
        review_reason=req.review_reason,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.get("/types", response_model=list[LeaveTypeOut])
def list_leave_types(
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LeaveTypeOut]:
    stmt = select(LeaveType).where(LeaveType.is_active.is_(True)).order_by(LeaveType.name)
    rows = db.scalars(stmt).all()
    return [LeaveTypeOut.model_validate(r) for r in rows]


@router.post("/types", response_model=LeaveTypeOut, status_code=status.HTTP_201_CREATED)
def create_leave_type(
    payload: LeaveTypeCreate,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> LeaveTypeOut:
    lt = LeaveType(
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        requires_document=payload.requires_document,
        is_active=True,
    )
    db.add(lt)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A leave type with this code or name already exists.",
        ) from exc
    record_audit_event(
        db,
        actor=current_user,
        action="LEAVE_TYPE_CREATED",
        entity_type="leave_type",
        entity_id=lt.id,
        summary=f"Created leave type {lt.code} ({lt.name}).",
    )
    db.commit()
    db.refresh(lt)
    return LeaveTypeOut.model_validate(lt)


@router.post("/entitlements", response_model=LeaveBalanceOut)
def set_leave_entitlement(
    payload: LeaveEntitlementSet,
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> LeaveBalanceOut:
    staff = db.get(StaffProfile, payload.staff_id)
    if staff is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )
    lt = db.get(LeaveType, payload.leave_type_id)
    if lt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave type not found.")

    ent = db.scalar(
        select(LeaveEntitlement).where(
            LeaveEntitlement.staff_id == staff.id,
            LeaveEntitlement.leave_type_id == lt.id,
            LeaveEntitlement.year == payload.year,
        )
    )
    if ent is None:
        ent = LeaveEntitlement(
            staff_id=staff.id,
            leave_type_id=lt.id,
            year=payload.year,
            total_days=payload.total_days,
        )
        db.add(ent)
    else:
        ent.total_days = payload.total_days
    db.flush()

    record_audit_event(
        db,
        actor=current_user,
        action="LEAVE_ENTITLEMENT_SET",
        entity_type="leave_entitlement",
        entity_id=ent.id,
        summary=f"Set {lt.code} entitlement for {staff.staff_code} ({payload.year}) to {payload.total_days} days.",
    )
    db.commit()
    return _compute_balance_for_type(db, staff.id, lt, payload.year)


def _compute_balance_for_type(
    db: Session, staff_id: int, lt: LeaveType, year: int
) -> LeaveBalanceOut:
    ent = db.scalar(
        select(LeaveEntitlement).where(
            LeaveEntitlement.staff_id == staff_id,
            LeaveEntitlement.leave_type_id == lt.id,
            LeaveEntitlement.year == year,
        )
    )
    reqs = db.scalars(
        select(LeaveRequest).where(
            LeaveRequest.staff_id == staff_id,
            LeaveRequest.leave_type_id == lt.id,
            LeaveRequest.status.in_(
                [RequestDecisionStatus.APPROVED, RequestDecisionStatus.PENDING]
            ),
        )
    ).all()
    used_days = sum(
        _days_inclusive(r.start_date, r.end_date)
        for r in reqs
        if r.status == RequestDecisionStatus.APPROVED and r.start_date.year == year
    )
    pending_days = sum(
        _days_inclusive(r.start_date, r.end_date)
        for r in reqs
        if r.status == RequestDecisionStatus.PENDING and r.start_date.year == year
    )
    configured = ent is not None
    total_days = ent.total_days if ent is not None else None
    remaining_days = (total_days - used_days) if total_days is not None else None
    return LeaveBalanceOut(
        leave_type_id=lt.id,
        leave_type_code=lt.code,
        leave_type_name=lt.name,
        year=year,
        configured=configured,
        total_days=total_days,
        used_days=used_days,
        pending_days=pending_days,
        remaining_days=remaining_days,
    )


@router.get("/balances/{staff_id}", response_model=list[LeaveBalanceOut])
def get_leave_balances(
    staff_id: int,
    year: int = Query(default=2026, ge=2020, le=2100),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LeaveBalanceOut]:
    target = db.get(StaffProfile, staff_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
        )
    assert_can_view_staff(current_user, target)
    types = db.scalars(
        select(LeaveType).where(LeaveType.is_active.is_(True)).order_by(LeaveType.name)
    ).all()
    return [_compute_balance_for_type(db, target.id, lt, year) for lt in types]


@router.get("/requests", response_model=list[LeaveRequestOut])
def list_leave_requests(
    status_filter: RequestDecisionStatus | None = Query(default=None, alias="status"),
    staff_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LeaveRequestOut]:
    stmt = (
        select(LeaveRequest)
        .join(LeaveRequest.staff)
        .options(
            joinedload(LeaveRequest.staff),
            joinedload(LeaveRequest.leave_type),
            joinedload(LeaveRequest.reviewed_by),
        )
        .order_by(LeaveRequest.start_date.desc(), LeaveRequest.id.desc())
    )
    if current_user.role == StaffRole.STAFF:
        stmt = stmt.where(LeaveRequest.staff_id == current_user.id)
    elif current_user.role == StaffRole.MANAGER:
        stmt = stmt.where(StaffProfile.department == current_user.department)

    if staff_id is not None:
        target = db.get(StaffProfile, staff_id)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Staff profile not found."
            )
        assert_can_view_staff(current_user, target)
        stmt = stmt.where(LeaveRequest.staff_id == staff_id)
    if status_filter is not None:
        stmt = stmt.where(LeaveRequest.status == status_filter)

    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    return [_leave_to_out(r) for r in rows]


@router.post("/requests", response_model=LeaveRequestOut, status_code=status.HTTP_201_CREATED)
def submit_leave_request(
    payload: LeaveRequestCreate,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveRequestOut:
    lt = db.get(LeaveType, payload.leave_type_id)
    if lt is None or not lt.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Active leave type not found."
        )

    overlap = db.scalar(
        select(LeaveRequest).where(
            LeaveRequest.staff_id == current_user.id,
            LeaveRequest.status.in_(
                [RequestDecisionStatus.PENDING, RequestDecisionStatus.APPROVED]
            ),
            LeaveRequest.start_date <= payload.end_date,
            LeaveRequest.end_date >= payload.start_date,
        )
    )
    if overlap is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Overlapping leave request (#{overlap.id}) already exists for these dates.",
        )

    req = LeaveRequest(
        staff_id=current_user.id,
        leave_type_id=lt.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason.strip(),
        status=RequestDecisionStatus.PENDING,
    )
    db.add(req)
    db.flush()

    record_audit_event(
        db,
        actor=current_user,
        action="LEAVE_REQUESTED",
        entity_type="leave_request",
        entity_id=req.id,
        summary=f"Submitted {lt.code} leave request #{req.id} ({payload.start_date} to {payload.end_date}).",
    )
    notify_department_managers(
        db,
        department=current_user.department,
        exclude_staff_id=current_user.id,
        event_type="LEAVE_REQUESTED",
        title="New leave request",
        message=f"{current_user.full_name} requested {lt.name} from {payload.start_date} to {payload.end_date}.",
        entity_type="leave_request",
        entity_id=req.id,
        dedupe_prefix=f"leave-req:{req.id}",
    )
    db.commit()
    loaded = db.scalar(
        select(LeaveRequest)
        .options(
            joinedload(LeaveRequest.staff),
            joinedload(LeaveRequest.leave_type),
            joinedload(LeaveRequest.reviewed_by),
        )
        .where(LeaveRequest.id == req.id)
    )
    return _leave_to_out(loaded)


@router.post("/requests/{request_id}/document", response_model=LeaveRequestOut)
async def upload_leave_document(
    request_id: int,
    file: UploadFile = File(...),
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveRequestOut:
    req = db.get(LeaveRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found."
        )
    if req.staff_id != current_user.id and current_user.role != StaffRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester or an administrator can upload supporting documents.",
        )
    if req.status != RequestDecisionStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Documents can only be attached to PENDING leave requests.",
        )

    old_key = req.supporting_doc_storage_key
    stored = await save_private_document(file)
    req.supporting_doc_original_name = stored.original_name
    req.supporting_doc_storage_key = stored.storage_key
    req.supporting_doc_content_type = stored.content_type
    req.supporting_doc_size_bytes = stored.size_bytes
    req.supporting_doc_sha256 = stored.sha256

    record_audit_event(
        db,
        actor=current_user,
        action="LEAVE_DOCUMENT_UPLOADED",
        entity_type="leave_request",
        entity_id=req.id,
        summary=f"Uploaded supporting document for leave request #{req.id}.",
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_private_document(stored.storage_key)
        raise
    if old_key and old_key != stored.storage_key:
        delete_private_document(old_key)

    loaded = db.scalar(
        select(LeaveRequest)
        .options(
            joinedload(LeaveRequest.staff),
            joinedload(LeaveRequest.leave_type),
            joinedload(LeaveRequest.reviewed_by),
        )
        .where(LeaveRequest.id == req.id)
    )
    return _leave_to_out(loaded)


@router.get("/requests/{request_id}/document")
def download_leave_document(
    request_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    req = db.scalar(
        select(LeaveRequest)
        .options(joinedload(LeaveRequest.staff))
        .where(LeaveRequest.id == request_id)
    )
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found."
        )
    assert_can_view_staff(current_user, req.staff)
    if not req.supporting_doc_storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No supporting document attached to this leave request.",
        )
    path = resolve_private_document(req.supporting_doc_storage_key)
    return FileResponse(
        path=path,
        media_type=req.supporting_doc_content_type or "application/octet-stream",
        filename=req.supporting_doc_original_name or f"leave-{req.id}-document",
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


@router.post("/requests/{request_id}/decision", response_model=LeaveRequestOut)
def decide_leave_request(
    request_id: int,
    payload: ApprovalDecisionRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveRequestOut:
    stmt = select(LeaveRequest).where(LeaveRequest.id == request_id)
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update(of=LeaveRequest)
    req = db.scalar(stmt)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found."
        )

    staff = db.get(StaffProfile, req.staff_id)
    assert_can_review_credential(current_user, staff)

    if req.status != RequestDecisionStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Leave request is already {req.status.value}.",
        )

    if payload.decision == "APPROVED":
        overlap_approved = db.scalar(
            select(LeaveRequest).where(
                LeaveRequest.staff_id == req.staff_id,
                LeaveRequest.id != req.id,
                LeaveRequest.status == RequestDecisionStatus.APPROVED,
                LeaveRequest.start_date <= req.end_date,
                LeaveRequest.end_date >= req.start_date,
            )
        )
        if overlap_approved is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Overlaps already approved leave (#{overlap_approved.id}).",
            )
        conflicting_shift = db.scalar(
            select(Shift).where(
                Shift.staff_id == req.staff_id,
                Shift.status == ShiftStatus.SCHEDULED,
                Shift.shift_date >= req.start_date,
                Shift.shift_date <= req.end_date,
            )
        )
        if conflicting_shift is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Staff member has scheduled shift (#{conflicting_shift.id}) during this leave window.",
            )
        req.status = RequestDecisionStatus.APPROVED
        action = "LEAVE_APPROVED"
    else:
        req.status = RequestDecisionStatus.REJECTED
        action = "LEAVE_REJECTED"

    req.reviewed_by_id = current_user.id
    req.reviewed_at = datetime.now(UTC)
    req.review_reason = payload.review_reason.strip() if payload.review_reason else None

    record_audit_event(
        db,
        actor=current_user,
        action=action,
        entity_type="leave_request",
        entity_id=req.id,
        summary=f"{action} for {staff.staff_code} ({req.start_date} to {req.end_date}).",
    )
    create_notification(
        db,
        recipient_id=req.staff_id,
        event_type=action,
        title=f"Leave request {req.status.value.lower()}",
        message=f"Your leave request ({req.start_date} to {req.end_date}) was {req.status.value.lower()}.",
        entity_type="leave_request",
        entity_id=req.id,
        dedupe_key=f"leave-decided:{req.id}",
    )
    db.commit()
    loaded = db.scalar(
        select(LeaveRequest)
        .options(
            joinedload(LeaveRequest.staff),
            joinedload(LeaveRequest.leave_type),
            joinedload(LeaveRequest.reviewed_by),
        )
        .where(LeaveRequest.id == req.id)
    )
    return _leave_to_out(loaded)


@router.post("/requests/{request_id}/cancel", response_model=LeaveRequestOut)
def cancel_leave_request(
    request_id: int,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveRequestOut:
    req = db.get(LeaveRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found."
        )
    if req.staff_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requester can cancel a leave request.",
        )
    if req.status != RequestDecisionStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only PENDING leave requests can be cancelled.",
        )
    req.status = RequestDecisionStatus.CANCELLED
    record_audit_event(
        db,
        actor=current_user,
        action="LEAVE_CANCELLED",
        entity_type="leave_request",
        entity_id=req.id,
        summary=f"Cancelled leave request #{req.id}.",
    )
    db.commit()
    loaded = db.scalar(
        select(LeaveRequest)
        .options(
            joinedload(LeaveRequest.staff),
            joinedload(LeaveRequest.leave_type),
            joinedload(LeaveRequest.reviewed_by),
        )
        .where(LeaveRequest.id == req.id)
    )
    return _leave_to_out(loaded)
