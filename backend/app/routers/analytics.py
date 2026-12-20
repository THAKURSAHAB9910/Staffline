import csv
import io
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AnalyticsDepartmentDaily,
    DimStaffHistory,
    EmploymentStatus,
    EtlRun,
    LeaveEntitlement,
    LeaveRequest,
    RequestDecisionStatus,
    ShiftChangeRequest,
    StaffProfile,
    StaffRole,
    Timesheet,
    TimesheetStatus,
)
from app.schemas import (
    AnalyticsDailyPointOut,
    AnalyticsMetricDefinitionsOut,
    AnalyticsOverviewOut,
    DimStaffHistoryOut,
)
from app.security import require_roles
from app.services.scd2 import reconstruct_staff_as_of

router = APIRouter(prefix="/api/analytics", tags=["Workforce Analytics"])

_METRIC_DEFINITIONS = AnalyticsMetricDefinitionsOut(
    scheduled_hours="Sum of scheduled non-cancelled shift durations minus break_minutes from ETL snapshots.",
    recorded_hours="Sum of submitted/approved timesheet durations minus break_minutes from ETL snapshots.",
    overtime_indicator_hours="Positive difference where recorded_hours exceed scheduled_hours per shift (operational indicator, not a payroll calculation).",
    shift_coverage_rate="covered_shifts_count / scheduled_shifts_count across the selected window; null when no shifts are scheduled.",
    credential_readiness_rate="ready_staff_count / active_staff_count at the latest snapshot; null when no active staff exist.",
    avg_approval_turnaround_hours="Mean hours from request creation to manager decision across reviewed leave and shift-change requests; null when none reviewed.",
)


@router.get("/overview", response_model=AnalyticsOverviewOut)
def get_analytics_overview(
    department: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewOut:
    today = date.today()
    eff_end = end_date or (today + timedelta(days=3))
    eff_start = start_date or (today - timedelta(days=3))
    if eff_end < eff_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="end_date must be on or after start_date.",
        )

    scope_dept: str | None = department.strip() if department else None
    if current_user.role == StaffRole.MANAGER:
        if scope_dept and scope_dept != current_user.department:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Managers can only view analytics for their own department.",
            )
        scope_dept = current_user.department

    stmt = (
        select(AnalyticsDepartmentDaily)
        .where(
            AnalyticsDepartmentDaily.snapshot_date >= eff_start,
            AnalyticsDepartmentDaily.snapshot_date <= eff_end,
        )
        .order_by(
            AnalyticsDepartmentDaily.snapshot_date.asc(), AnalyticsDepartmentDaily.department.asc()
        )
    )
    if scope_dept:
        stmt = stmt.where(AnalyticsDepartmentDaily.department == scope_dept)
    snaps = list(db.scalars(stmt).all())

    latest_etl = db.scalar(select(EtlRun).order_by(EtlRun.started_at.desc()).limit(1))

    # Live operational metrics (distinct from ETL historical snapshots)
    staff_stmt = select(StaffProfile).where(
        StaffProfile.employment_status == EmploymentStatus.ACTIVE
    )
    if scope_dept:
        staff_stmt = staff_stmt.where(StaffProfile.department == scope_dept)
    live_staff = list(db.scalars(staff_stmt).all())
    live_staff_ids = {s.id for s in live_staff}

    live_pending_approvals = 0
    if live_staff_ids:
        live_pending_approvals = (
            (
                db.scalar(
                    select(func.count(LeaveRequest.id)).where(
                        LeaveRequest.staff_id.in_(live_staff_ids),
                        LeaveRequest.status == RequestDecisionStatus.PENDING,
                    )
                )
                or 0
            )
            + (
                db.scalar(
                    select(func.count(ShiftChangeRequest.id)).where(
                        ShiftChangeRequest.requester_id.in_(live_staff_ids),
                        ShiftChangeRequest.status == RequestDecisionStatus.PENDING,
                    )
                )
                or 0
            )
            + (
                db.scalar(
                    select(func.count(Timesheet.id)).where(
                        Timesheet.staff_id.in_(live_staff_ids),
                        Timesheet.status == TimesheetStatus.SUBMITTED,
                    )
                )
                or 0
            )
        )

    configured_entitlements = 0
    staff_with_entitlements: set[int] = set()
    if live_staff_ids:
        ent_rows = list(
            db.scalars(
                select(LeaveEntitlement).where(
                    LeaveEntitlement.staff_id.in_(live_staff_ids),
                    LeaveEntitlement.year == today.year,
                )
            ).all()
        )
        configured_entitlements = len(ent_rows)
        staff_with_entitlements = {e.staff_id for e in ent_rows}

    total_sched_hrs = round(sum(s.scheduled_hours for s in snaps), 2)
    total_rec_hrs = round(sum(s.recorded_hours for s in snaps), 2)
    total_ot_hrs = round(sum(s.overtime_indicator_hours for s in snaps), 2)
    total_sched_shifts = sum(s.scheduled_shifts_count for s in snaps)
    total_cov_shifts = sum(s.covered_shifts_count for s in snaps)
    coverage_rate = (
        round(total_cov_shifts / total_sched_shifts, 4) if total_sched_shifts > 0 else None
    )

    readiness_rate: float | None = None
    if snaps:
        latest_date = max(s.snapshot_date for s in snaps)
        latest_snaps = [s for s in snaps if s.snapshot_date == latest_date]
        denom = sum(s.active_staff_count for s in latest_snaps)
        num = sum(s.ready_staff_count for s in latest_snaps)
        if denom > 0:
            readiness_rate = round(num / denom, 4)

    turnaround_vals = [
        s.avg_approval_turnaround_hours
        for s in snaps
        if s.avg_approval_turnaround_hours is not None
    ]
    avg_turnaround = (
        round(sum(turnaround_vals) / len(turnaround_vals), 2) if turnaround_vals else None
    )

    return AnalyticsOverviewOut(
        scope_department=scope_dept,
        start_date=eff_start,
        end_date=eff_end,
        has_historical_data=len(snaps) > 0,
        last_etl_run_at=latest_etl.finished_at or latest_etl.started_at if latest_etl else None,
        last_etl_status=latest_etl.status.value if latest_etl else None,
        live_active_staff_count=len(live_staff),
        live_pending_approvals_count=live_pending_approvals,
        configured_entitlements_count=configured_entitlements,
        unconfigured_entitlement_staff_count=len(live_staff_ids - staff_with_entitlements),
        total_scheduled_hours=total_sched_hrs,
        total_recorded_hours=total_rec_hrs,
        total_overtime_indicator_hours=total_ot_hrs,
        shift_coverage_rate=coverage_rate,
        credential_readiness_rate=readiness_rate,
        avg_approval_turnaround_hours=avg_turnaround,
        daily_series=[
            AnalyticsDailyPointOut(
                snapshot_date=s.snapshot_date,
                department=s.department,
                active_staff_count=s.active_staff_count,
                scheduled_shifts_count=s.scheduled_shifts_count,
                covered_shifts_count=s.covered_shifts_count,
                scheduled_hours=s.scheduled_hours,
                recorded_hours=s.recorded_hours,
                overtime_indicator_hours=s.overtime_indicator_hours,
                approved_leave_requests_count=s.approved_leave_requests_count,
                pending_approvals_count=s.pending_approvals_count,
                verified_credentials_count=s.verified_credentials_count,
                ready_staff_count=s.ready_staff_count,
                avg_approval_turnaround_hours=s.avg_approval_turnaround_hours,
            )
            for s in snaps
        ],
        metric_definitions=_METRIC_DEFINITIONS,
    )


@router.get("/history/staff", response_model=list[DimStaffHistoryOut])
def get_staff_scd2_history(
    department: str | None = Query(default=None),
    as_of: datetime | None = Query(default=None),
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> list[DimStaffHistoryOut]:
    scope_dept = department.strip() if department else None
    if current_user.role == StaffRole.MANAGER:
        if scope_dept and scope_dept != current_user.department:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Managers can only view dimension history for their own department.",
            )
        scope_dept = current_user.department

    if as_of is not None:
        rows = reconstruct_staff_as_of(db, as_of=as_of, department=scope_dept)
    else:
        stmt = select(DimStaffHistory).order_by(
            DimStaffHistory.staff_id.asc(), DimStaffHistory.effective_from.desc()
        )
        if scope_dept:
            stmt = stmt.where(DimStaffHistory.department == scope_dept)
        rows = list(db.scalars(stmt).all())
    return [DimStaffHistoryOut.model_validate(r) for r in rows]


def _safe_csv_cell(val: object) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{s}"
    return s


@router.get("/export")
def export_analytics_csv(
    department: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    overview = get_analytics_overview(
        department=department,
        start_date=start_date,
        end_date=end_date,
        current_user=current_user,
        db=db,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "snapshot_date",
            "department",
            "active_staff_count",
            "scheduled_shifts_count",
            "covered_shifts_count",
            "scheduled_hours",
            "recorded_hours",
            "overtime_indicator_hours",
            "approved_leave_requests_count",
            "pending_approvals_count",
            "verified_credentials_count",
            "ready_staff_count",
            "avg_approval_turnaround_hours",
        ]
    )
    for pt in overview.daily_series:
        writer.writerow(
            [
                _safe_csv_cell(pt.snapshot_date.isoformat()),
                _safe_csv_cell(pt.department),
                pt.active_staff_count,
                pt.scheduled_shifts_count,
                pt.covered_shifts_count,
                pt.scheduled_hours,
                pt.recorded_hours,
                pt.overtime_indicator_hours,
                pt.approved_leave_requests_count,
                pt.pending_approvals_count,
                pt.verified_credentials_count,
                pt.ready_staff_count,
                ""
                if pt.avg_approval_turnaround_hours is None
                else pt.avg_approval_turnaround_hours,
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="staffline-analytics.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )
