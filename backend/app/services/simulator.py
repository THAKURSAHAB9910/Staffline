from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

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
from app.services.risk_radar import compute_department_readiness_score

ScenarioType = Literal[
    "STAFF_UNAVAILABLE",
    "CONCURRENT_LEAVE",
    "CREDENTIAL_EXPIRED",
    "SHIFT_TIME_CHANGE",
    "CAPACITY_REDUCTION",
]


def run_what_if_simulation(
    db: Session,
    *,
    actor: StaffProfile,
    scenario_type: ScenarioType,
    department: str | None = None,
    staff_ids: list[int] | None = None,
    shift_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    new_start_at: datetime | None = None,
    new_end_at: datetime | None = None,
    capacity_reduction_count: int = 1,
) -> dict[str, Any]:
    """Run an isolated, read-only What-If workforce simulation. Never mutates DB state."""
    scoped_dept = (
        actor.department if actor.role.value == "MANAGER" else (department or actor.department)
    )
    today = date.today()
    win_start = start_date or today
    win_end = end_date or (today + timedelta(days=7))
    if win_end < win_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="end_date must be on or after start_date.",
        )

    dept_staff = list(
        db.scalars(
            select(StaffProfile)
            .where(StaffProfile.department == scoped_dept)
            .order_by(StaffProfile.full_name.asc())
        ).all()
    )
    staff_by_id = {s.id: s for s in dept_staff}

    target_ids = list(staff_ids or [])
    for sid in target_ids:
        if sid not in staff_by_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Staff #{sid} is outside your authorized department ({scoped_dept}).",
            )

    shifts = list(
        db.scalars(
            select(Shift)
            .where(
                Shift.department == scoped_dept,
                Shift.shift_date >= win_start,
                Shift.shift_date <= win_end,
                Shift.status != ShiftStatus.CANCELLED,
            )
            .order_by(Shift.start_at.asc())
        ).all()
    )

    approved_leaves = (
        list(
            db.scalars(
                select(LeaveRequest).where(
                    LeaveRequest.staff_id.in_(list(staff_by_id.keys())),
                    LeaveRequest.status == RequestDecisionStatus.APPROVED,
                    LeaveRequest.end_date >= win_start,
                    LeaveRequest.start_date <= win_end,
                )
            ).all()
        )
        if staff_by_id
        else []
    )

    readiness_map = {
        s.id: compute_staff_readiness(db, s, as_of_date=today).overall_status for s in dept_staff
    }
    baseline_score = compute_department_readiness_score(
        db, department=scoped_dept, horizon_days=max(1, (win_end - win_start).days + 1)
    )

    impacted_shifts: list[dict[str, Any]] = []
    conflicts: list[str] = []
    feasible_alternatives: list[dict[str, Any]] = []

    def _find_replacements(sh: Shift, excluded_ids: set[int]) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for cand in dept_staff:
            if cand.id in excluded_ids:
                continue
            if cand.employment_status != EmploymentStatus.ACTIVE:
                continue
            if readiness_map.get(cand.id) != "READY":
                continue
            has_overlap = any(
                other.staff_id == cand.id
                and other.id != sh.id
                and other.start_at < sh.end_at
                and other.end_at > sh.start_at
                for other in shifts
            )
            if has_overlap:
                continue
            on_leave = any(
                lv.staff_id == cand.id and lv.start_date <= sh.shift_date <= lv.end_date
                for lv in approved_leaves
            )
            if on_leave:
                continue
            candidates.append(
                {
                    "shift_id": sh.id,
                    "shift_date": sh.shift_date.isoformat(),
                    "candidate_staff_id": cand.id,
                    "candidate_staff_code": cand.staff_code,
                    "candidate_name": cand.full_name,
                    "reason": (
                        f"{cand.full_name} ({cand.job_role}) is ACTIVE in {scoped_dept}, "
                        "credential-READY, has no overlapping shifts, and is not on approved leave."
                    ),
                }
            )
        return candidates[:3]

    excluded = set(target_ids)
    if scenario_type in {"STAFF_UNAVAILABLE", "CONCURRENT_LEAVE", "CREDENTIAL_EXPIRED"}:
        if not excluded and dept_staff:
            excluded = {dept_staff[0].id}
        for sh in shifts:
            if sh.staff_id in excluded:
                st = staff_by_id.get(sh.staff_id)
                reason_txt = (
                    "simulated unavailable"
                    if scenario_type == "STAFF_UNAVAILABLE"
                    else "simulated concurrent leave"
                    if scenario_type == "CONCURRENT_LEAVE"
                    else "simulated credential expiration"
                )
                impacted_shifts.append(
                    {
                        "shift_id": sh.id,
                        "shift_date": sh.shift_date.isoformat(),
                        "staff_code": st.staff_code if st else str(sh.staff_id),
                        "staff_name": st.full_name if st else str(sh.staff_id),
                        "impact": reason_txt,
                    }
                )
                conflicts.append(
                    f"Shift #{sh.id} ({sh.shift_date.isoformat()}) loses coverage from {st.full_name if st else sh.staff_id} ({reason_txt})."
                )
                feasible_alternatives.extend(_find_replacements(sh, excluded))

    elif scenario_type == "SHIFT_TIME_CHANGE":
        target_shift = next((s for s in shifts if s.id == shift_id), shifts[0] if shifts else None)
        if target_shift is None:
            conflicts.append("No scheduled shift found in the selected window to move.")
        else:
            ns = new_start_at or (target_shift.start_at + timedelta(hours=2))
            ne = new_end_at or (target_shift.end_at + timedelta(hours=2))
            if ns.tzinfo is None:
                ns = ns.replace(tzinfo=UTC)
            if ne.tzinfo is None:
                ne = ne.replace(tzinfo=UTC)
            if ne <= ns:
                conflicts.append("Proposed new_end_at must be after new_start_at.")
            else:
                impacted_shifts.append(
                    {
                        "shift_id": target_shift.id,
                        "shift_date": ns.date().isoformat(),
                        "staff_code": staff_by_id[target_shift.staff_id].staff_code
                        if target_shift.staff_id in staff_by_id
                        else str(target_shift.staff_id),
                        "staff_name": staff_by_id[target_shift.staff_id].full_name
                        if target_shift.staff_id in staff_by_id
                        else str(target_shift.staff_id),
                        "impact": f"moved from {target_shift.start_at.isoformat()} to {ns.isoformat()}",
                    }
                )
                for other in shifts:
                    if (
                        other.id != target_shift.id
                        and other.staff_id == target_shift.staff_id
                        and other.start_at < ne
                        and other.end_at > ns
                    ):
                        conflicts.append(
                            f"Moving shift #{target_shift.id} conflicts with existing shift #{other.id}."
                        )
                feasible_alternatives.extend(
                    _find_replacements(target_shift, {target_shift.staff_id})
                )

    elif scenario_type == "CAPACITY_REDUCTION":
        ready_staff = [
            s
            for s in dept_staff
            if s.employment_status == EmploymentStatus.ACTIVE and readiness_map.get(s.id) == "READY"
        ]
        drop_count = max(1, min(capacity_reduction_count, len(ready_staff)))
        dropped = {s.id for s in ready_staff[:drop_count]}
        for sh in shifts:
            if sh.staff_id in dropped:
                st = staff_by_id[sh.staff_id]
                impacted_shifts.append(
                    {
                        "shift_id": sh.id,
                        "shift_date": sh.shift_date.isoformat(),
                        "staff_code": st.staff_code,
                        "staff_name": st.full_name,
                        "impact": "capacity reduction",
                    }
                )
                conflicts.append(
                    f"Shift #{sh.id} ({sh.shift_date.isoformat()}) impacted by -{drop_count} staff capacity."
                )
                feasible_alternatives.extend(_find_replacements(sh, dropped))

    total_shifts = len(shifts)
    before_cov = baseline_score["contributing_factors"]["covered_ready_shifts_count"]
    after_cov = max(0, before_cov - len(impacted_shifts))
    score_delta = round(
        (-30.0 * (len(impacted_shifts) / total_shifts)) if total_shifts > 0 else 0.0, 1
    )
    projected_score = max(0.0, round(baseline_score["score"] + score_delta, 1))

    return {
        "scenario_type": scenario_type,
        "department": scoped_dept,
        "window_start": win_start.isoformat(),
        "window_end": win_end.isoformat(),
        "mutated_production_data": False,
        "before_summary": {
            "readiness_score": baseline_score["score"],
            "total_shifts": total_shifts,
            "covered_ready_shifts": before_cov,
        },
        "after_summary": {
            "projected_readiness_score": projected_score,
            "impacted_shifts_count": len(impacted_shifts),
            "projected_covered_ready_shifts": after_cov,
        },
        "impacted_shifts": impacted_shifts,
        "conflicts": conflicts,
        "feasible_alternatives": feasible_alternatives[:10],
    }
