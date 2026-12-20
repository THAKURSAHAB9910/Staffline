from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    CredentialStatus,
    EmploymentStatus,
    LeaveRequest,
    Notification,
    RequestDecisionStatus,
    Shift,
    ShiftChangeRequest,
    ShiftStatus,
    StaffCredential,
    StaffProfile,
    StaffRole,
    Timesheet,
    TimesheetStatus,
)
from app.routers.schedules import _shift_to_out
from app.schemas import ManagerDashboardOut, StaffDashboardOut
from app.security import get_current_user
from app.services.readiness import compute_staff_readiness

router = APIRouter(prefix="/api/dashboard", tags=["Workforce Dashboards"])


@router.get("/staff", response_model=StaffDashboardOut)
def get_staff_dashboard(
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StaffDashboardOut:
    today = datetime.now(UTC).date()
    shifts = db.scalars(
        select(Shift)
        .options(joinedload(Shift.staff))
        .where(
            Shift.staff_id == current_user.id,
            Shift.status == ShiftStatus.SCHEDULED,
            Shift.shift_date >= today,
        )
        .order_by(Shift.start_at.asc())
        .limit(10)
    ).all()

    readiness = compute_staff_readiness(db, current_user).overall_status
    cache = {current_user.id: readiness}

    pending_shift_changes = db.scalar(
        select(func.count(ShiftChangeRequest.id)).where(
            ShiftChangeRequest.requester_id == current_user.id,
            ShiftChangeRequest.status == RequestDecisionStatus.PENDING,
        )
    )
    pending_leave = db.scalar(
        select(func.count(LeaveRequest.id)).where(
            LeaveRequest.staff_id == current_user.id,
            LeaveRequest.status == RequestDecisionStatus.PENDING,
        )
    )
    approved_leave_upcoming = db.scalar(
        select(func.count(LeaveRequest.id)).where(
            LeaveRequest.staff_id == current_user.id,
            LeaveRequest.status == RequestDecisionStatus.APPROVED,
            LeaveRequest.end_date >= today,
        )
    )
    submitted_ts = db.scalar(
        select(func.count(Timesheet.id)).where(
            Timesheet.staff_id == current_user.id,
            Timesheet.status == TimesheetStatus.SUBMITTED,
        )
    )
    rejected_ts = db.scalar(
        select(func.count(Timesheet.id)).where(
            Timesheet.staff_id == current_user.id,
            Timesheet.status == TimesheetStatus.REJECTED,
        )
    )
    unread_notes = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.recipient_id == current_user.id,
            Notification.is_read.is_(False),
        )
    )

    return StaffDashboardOut(
        upcoming_shifts=[_shift_to_out(db, s, cache) for s in shifts],
        pending_shift_changes_count=int(pending_shift_changes or 0),
        pending_leave_count=int(pending_leave or 0),
        approved_leave_upcoming_count=int(approved_leave_upcoming or 0),
        submitted_timesheets_count=int(submitted_ts or 0),
        rejected_timesheets_count=int(rejected_ts or 0),
        unread_notifications_count=int(unread_notes or 0),
        credential_readiness_status=readiness,
    )


@router.get("/manager", response_model=ManagerDashboardOut)
def get_manager_dashboard(
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ManagerDashboardOut:
    if current_user.role == StaffRole.STAFF:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only managers and administrators can view the manager dashboard.",
        )

    today = datetime.now(UTC).date()
    is_admin = current_user.role == StaffRole.ADMIN
    dept_label = "All Departments" if is_admin else current_user.department

    staff_stmt = select(func.count(StaffProfile.id)).where(
        StaffProfile.employment_status == EmploymentStatus.ACTIVE
    )
    shifts_stmt = select(func.count(Shift.id)).where(
        Shift.status == ShiftStatus.SCHEDULED, Shift.shift_date >= today
    )
    sc_stmt = (
        select(func.count(ShiftChangeRequest.id))
        .join(ShiftChangeRequest.shift)
        .where(ShiftChangeRequest.status == RequestDecisionStatus.PENDING)
    )
    leave_pending_stmt = (
        select(func.count(LeaveRequest.id))
        .join(LeaveRequest.staff)
        .where(LeaveRequest.status == RequestDecisionStatus.PENDING)
    )
    ts_sub_stmt = (
        select(func.count(Timesheet.id))
        .join(Timesheet.shift)
        .where(Timesheet.status == TimesheetStatus.SUBMITTED)
    )
    cred_pending_stmt = (
        select(func.count(StaffCredential.id))
        .join(StaffCredential.staff)
        .where(
            StaffCredential.verification_status.in_(
                [CredentialStatus.PENDING, CredentialStatus.UNDER_REVIEW]
            )
        )
    )
    hist_leave_stmt = (
        select(func.count(LeaveRequest.id))
        .join(LeaveRequest.staff)
        .where(LeaveRequest.status == RequestDecisionStatus.APPROVED)
    )
    hist_ts_stmt = (
        select(func.count(Timesheet.id))
        .join(Timesheet.shift)
        .where(Timesheet.status == TimesheetStatus.APPROVED)
    )

    if not is_admin:
        dept = current_user.department
        staff_stmt = staff_stmt.where(StaffProfile.department == dept)
        shifts_stmt = shifts_stmt.where(Shift.department == dept)
        sc_stmt = sc_stmt.where(Shift.department == dept)
        leave_pending_stmt = leave_pending_stmt.where(StaffProfile.department == dept)
        ts_sub_stmt = ts_sub_stmt.where(Shift.department == dept)
        cred_pending_stmt = cred_pending_stmt.where(StaffProfile.department == dept)
        hist_leave_stmt = hist_leave_stmt.where(StaffProfile.department == dept)
        hist_ts_stmt = hist_ts_stmt.where(Shift.department == dept)

    # Upcoming leave overlaps (pairs of approved/pending leaves in scope overlapping in dates)
    upcoming_leaves_stmt = (
        select(LeaveRequest)
        .join(LeaveRequest.staff)
        .where(
            LeaveRequest.status.in_(
                [RequestDecisionStatus.APPROVED, RequestDecisionStatus.PENDING]
            ),
            LeaveRequest.end_date >= today,
        )
    )
    if not is_admin:
        upcoming_leaves_stmt = upcoming_leaves_stmt.where(
            StaffProfile.department == current_user.department
        )
    upcoming_leaves = db.scalars(upcoming_leaves_stmt).all()
    overlap_pairs = 0
    for i in range(len(upcoming_leaves)):
        for j in range(i + 1, len(upcoming_leaves)):
            a, b = upcoming_leaves[i], upcoming_leaves[j]
            if (
                a.staff_id != b.staff_id
                and a.start_date <= b.end_date
                and b.start_date <= a.end_date
            ):
                overlap_pairs += 1

    unread_notes = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.recipient_id == current_user.id,
            Notification.is_read.is_(False),
        )
    )

    return ManagerDashboardOut(
        department=dept_label,
        active_staff_count=int(db.scalar(staff_stmt) or 0),
        upcoming_shifts_count=int(db.scalar(shifts_stmt) or 0),
        pending_shift_changes_count=int(db.scalar(sc_stmt) or 0),
        pending_leave_requests_count=int(db.scalar(leave_pending_stmt) or 0),
        submitted_timesheets_count=int(db.scalar(ts_sub_stmt) or 0),
        pending_credentials_count=int(db.scalar(cred_pending_stmt) or 0),
        upcoming_leave_overlaps_count=overlap_pairs,
        unread_notifications_count=int(unread_notes or 0),
        historical_approved_leaves_count=int(db.scalar(hist_leave_stmt) or 0),
        historical_approved_timesheets_count=int(db.scalar(hist_ts_stmt) or 0),
    )
