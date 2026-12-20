from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    CredentialStatus,
    CredentialType,
    EmploymentStatus,
    LeaveEntitlement,
    LeaveRequest,
    PolicyDocument,
    PolicyProcessingStatus,
    PolicyVersion,
    PolicyVersionStatus,
    RequestDecisionStatus,
    Shift,
    ShiftChangeRequest,
    ShiftStatus,
    StaffCredential,
    StaffProfile,
    Timesheet,
    TimesheetStatus,
)
from app.services.readiness import compute_staff_readiness


def _scope_departments(db: Session, department: str | None) -> list[str]:
    if department:
        return [department.strip()]
    depts = sorted(
        {d for d in db.scalars(select(StaffProfile.department)).all() if d and d.strip()}
    )
    return depts


def _find_applicable_policy_citations(
    db: Session, *, department: str | None, keywords: tuple[str, ...]
) -> list[dict[str, Any]]:
    docs = list(db.scalars(select(PolicyDocument)).all())
    citations: list[dict[str, Any]] = []
    for doc in docs:
        if doc.department and department and doc.department != department:
            continue
        active_ver = db.scalar(
            select(PolicyVersion).where(
                PolicyVersion.document_id == doc.id,
                PolicyVersion.status == PolicyVersionStatus.ACTIVE,
                PolicyVersion.processing_status == PolicyProcessingStatus.READY,
            )
        )
        if active_ver is None:
            continue
        hay = f"{doc.title} {doc.category} {doc.description}".lower()
        if any(k in hay for k in keywords):
            citations.append(
                {
                    "document_id": doc.id,
                    "document_code": doc.code,
                    "document_title": doc.title,
                    "version_number": active_ver.version_number,
                }
            )
    return citations[:2]


def analyze_workforce_risks(
    db: Session,
    *,
    department: str | None = None,
    horizon_days: int = 14,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    today = now.date()
    horizon_end = today + timedelta(days=horizon_days)
    depts = _scope_departments(db, department)

    staff_stmt = select(StaffProfile)
    if department:
        staff_stmt = staff_stmt.where(StaffProfile.department == department)
    all_staff = list(db.scalars(staff_stmt).all())
    staff_by_id = {s.id: s for s in all_staff}
    staff_ids = set(staff_by_id.keys())

    shifts_stmt = select(Shift).where(
        Shift.shift_date >= today,
        Shift.shift_date <= horizon_end,
        Shift.status != ShiftStatus.CANCELLED,
    )
    if department:
        shifts_stmt = shifts_stmt.where(Shift.department == department)
    upcoming_shifts = list(db.scalars(shifts_stmt.order_by(Shift.start_at.asc())).all())

    all_creds = (
        list(
            db.scalars(select(StaffCredential).where(StaffCredential.staff_id.in_(staff_ids))).all()
        )
        if staff_ids
        else []
    )
    cred_types = {c.id: c for c in db.scalars(select(CredentialType)).all()}

    approved_leaves = (
        list(
            db.scalars(
                select(LeaveRequest).where(
                    LeaveRequest.staff_id.in_(staff_ids),
                    LeaveRequest.status == RequestDecisionStatus.APPROVED,
                    LeaveRequest.end_date >= today,
                    LeaveRequest.start_date <= horizon_end,
                )
            ).all()
        )
        if staff_ids
        else []
    )
    pending_leaves = (
        list(
            db.scalars(
                select(LeaveRequest).where(
                    LeaveRequest.staff_id.in_(staff_ids),
                    LeaveRequest.status == RequestDecisionStatus.PENDING,
                )
            ).all()
        )
        if staff_ids
        else []
    )
    pending_shift_changes = (
        list(
            db.scalars(
                select(ShiftChangeRequest).where(
                    ShiftChangeRequest.requester_id.in_(staff_ids),
                    ShiftChangeRequest.status == RequestDecisionStatus.PENDING,
                )
            ).all()
        )
        if staff_ids
        else []
    )
    submitted_timesheets = (
        list(
            db.scalars(
                select(Timesheet).where(
                    Timesheet.staff_id.in_(staff_ids),
                    Timesheet.status == TimesheetStatus.SUBMITTED,
                )
            ).all()
        )
        if staff_ids
        else []
    )
    current_entitlements = (
        list(
            db.scalars(
                select(LeaveEntitlement).where(
                    LeaveEntitlement.staff_id.in_(staff_ids),
                    LeaveEntitlement.year == today.year,
                )
            ).all()
        )
        if staff_ids
        else []
    )

    readiness_by_staff = {s.id: compute_staff_readiness(db, s, as_of_date=today) for s in all_staff}

    cred_policy_cites = _find_applicable_policy_citations(
        db, department=department, keywords=("credential", "compliance", "licens", "sop")
    )
    sched_policy_cites = _find_applicable_policy_citations(
        db, department=department, keywords=("shift", "schedul", "leave", "overtime", "fatigue")
    )

    findings: list[dict[str, Any]] = []

    # 1. Inactive staff with scheduled upcoming shifts
    for sh in upcoming_shifts:
        st = staff_by_id.get(sh.staff_id)
        if st and st.employment_status != EmploymentStatus.ACTIVE:
            findings.append(
                {
                    "finding_id": f"inactive-shift-{sh.id}",
                    "category": "INACTIVE_STAFF_SCHEDULED",
                    "classification": "CONFIRMED_CONFLICT",
                    "severity": "HIGH",
                    "department": sh.department,
                    "relevant_dates": [sh.shift_date.isoformat()],
                    "explanation": f"{st.full_name} ({st.staff_code}) has status {st.employment_status.value} but is assigned to shift #{sh.id}.",
                    "supporting_records": [f"shift:{sh.id}", f"staff:{st.staff_code}"],
                    "policy_citations": sched_policy_cites,
                    "recommended_action": "Cancel or reassign the shift to an active, credential-ready staff member.",
                    "requires_manager_approval": True,
                    "resolution_status": "OPEN",
                }
            )

    # 2. Scheduled during approved leave
    for sh in upcoming_shifts:
        for lv in approved_leaves:
            if lv.staff_id == sh.staff_id and lv.start_date <= sh.shift_date <= lv.end_date:
                st = staff_by_id.get(sh.staff_id)
                findings.append(
                    {
                        "finding_id": f"leave-shift-{sh.id}-{lv.id}",
                        "category": "SCHEDULED_DURING_APPROVED_LEAVE",
                        "classification": "CONFIRMED_CONFLICT",
                        "severity": "HIGH",
                        "department": sh.department,
                        "relevant_dates": [sh.shift_date.isoformat()],
                        "explanation": f"{st.full_name if st else sh.staff_id} is scheduled on shift #{sh.id} during approved leave #{lv.id} ({lv.start_date} to {lv.end_date}).",
                        "supporting_records": [f"shift:{sh.id}", f"leave:{lv.id}"],
                        "policy_citations": sched_policy_cites,
                        "recommended_action": "Assign an eligible replacement and cancel or swap the conflicting shift.",
                        "requires_manager_approval": True,
                        "resolution_status": "OPEN",
                    }
                )

    # 3. Missing/expired credentials on upcoming shifts
    for sh in upcoming_shifts:
        rd = readiness_by_staff.get(sh.staff_id)
        if rd and rd.overall_status != "READY":
            st = staff_by_id.get(sh.staff_id)
            issues = [f"{a.credential_type_name}: {a.reason}" for a in rd.attention_items[:2]]
            findings.append(
                {
                    "finding_id": f"unready-shift-{sh.id}",
                    "category": "UNREADY_STAFF_SCHEDULED",
                    "classification": "CONFIRMED_CONFLICT",
                    "severity": "HIGH",
                    "department": sh.department,
                    "relevant_dates": [sh.shift_date.isoformat()],
                    "explanation": f"{st.full_name if st else sh.staff_id} is scheduled for shift #{sh.id} but readiness is ACTION_REQUIRED ({'; '.join(issues)}).",
                    "supporting_records": [
                        f"shift:{sh.id}",
                        f"staff:{st.staff_code if st else sh.staff_id}",
                    ],
                    "policy_citations": cred_policy_cites,
                    "recommended_action": "Verify pending credentials or reassign shift to a READY staff member.",
                    "requires_manager_approval": True,
                    "resolution_status": "OPEN",
                }
            )

    # 4. Credentials expiring within horizon
    for cred in all_creds:
        if (
            cred.verification_status == CredentialStatus.VERIFIED
            and cred.expiry_date is not None
            and today <= cred.expiry_date <= horizon_end
        ):
            st = staff_by_id.get(cred.staff_id)
            ct = cred_types.get(cred.credential_type_id)
            affected_shifts = [
                f"shift:{sh.id}"
                for sh in upcoming_shifts
                if sh.staff_id == cred.staff_id and sh.shift_date >= cred.expiry_date
            ]
            findings.append(
                {
                    "finding_id": f"expiring-cred-{cred.id}",
                    "category": "CREDENTIAL_EXPIRING_SOON",
                    "classification": "CONFIRMED_CONFLICT" if affected_shifts else "POTENTIAL_RISK",
                    "severity": "HIGH" if affected_shifts else "MEDIUM",
                    "department": st.department if st else (department or "Unknown"),
                    "relevant_dates": [cred.expiry_date.isoformat()],
                    "explanation": f"{ct.name if ct else 'Credential'} for {st.full_name if st else cred.staff_id} expires on {cred.expiry_date.isoformat()}"
                    + (
                        f" before {len(affected_shifts)} scheduled shift(s)."
                        if affected_shifts
                        else "."
                    ),
                    "supporting_records": [f"credential:{cred.id}", *affected_shifts[:3]],
                    "policy_citations": cred_policy_cites,
                    "recommended_action": "Request renewal evidence and verify before the expiration date.",
                    "requires_manager_approval": False,
                    "resolution_status": "OPEN",
                }
            )

    # 5. Pending shift-change requests without replacement or targeting unready replacement
    for sc in pending_shift_changes:
        sh = next((s for s in upcoming_shifts if s.id == sc.shift_id), None)
        dept_name = (
            sh.department
            if sh
            else (
                staff_by_id.get(sc.requester_id).department
                if sc.requester_id in staff_by_id
                else "Unknown"
            )
        )
        rep_rd = (
            readiness_by_staff.get(sc.proposed_replacement_id)
            if sc.proposed_replacement_id
            else None
        )
        if sc.proposed_replacement_id is None or (rep_rd and rep_rd.overall_status != "READY"):
            findings.append(
                {
                    "finding_id": f"shift-change-risk-{sc.id}",
                    "category": "SHIFT_CHANGE_COVERAGE_RISK",
                    "classification": "POTENTIAL_RISK",
                    "severity": "MEDIUM",
                    "department": dept_name,
                    "relevant_dates": [sh.shift_date.isoformat()] if sh else [],
                    "explanation": (
                        f"Pending shift-change #{sc.id} has no replacement proposed."
                        if sc.proposed_replacement_id is None
                        else f"Pending shift-change #{sc.id} proposes replacement staff #{sc.proposed_replacement_id} whose readiness is ACTION_REQUIRED."
                    ),
                    "supporting_records": [f"shift_change:{sc.id}"],
                    "policy_citations": sched_policy_cites,
                    "recommended_action": "Run What-If simulation to identify an eligible READY replacement before deciding.",
                    "requires_manager_approval": True,
                    "resolution_status": "OPEN",
                }
            )

    # 6. Pending operational approvals / unapproved timesheets
    stale_cutoff = now - timedelta(hours=48)
    stale_leaves = [lv for lv in pending_leaves if lv.created_at and lv.created_at <= stale_cutoff]
    if stale_leaves or submitted_timesheets:
        findings.append(
            {
                "finding_id": f"approval-bottleneck-{department or 'all'}",
                "category": "APPROVAL_BOTTLENECK",
                "classification": "POTENTIAL_RISK" if stale_leaves else "INFORMATIONAL",
                "severity": "MEDIUM" if stale_leaves else "LOW",
                "department": department or (depts[0] if len(depts) == 1 else "All Authorized"),
                "relevant_dates": [today.isoformat()],
                "explanation": f"{len(pending_leaves)} pending leave request(s) ({len(stale_leaves)} >48h old) and {len(submitted_timesheets)} submitted timesheet(s) awaiting review.",
                "supporting_records": [
                    *[f"leave:{lv.id}" for lv in pending_leaves[:3]],
                    *[f"timesheet:{ts.id}" for ts in submitted_timesheets[:3]],
                ],
                "policy_citations": [],
                "recommended_action": "Review pending approvals in the Manager Approval Queue.",
                "requires_manager_approval": True,
                "resolution_status": "OPEN",
            }
        )

    # 7. Missing leave entitlement configuration (missing info, never fabricated)
    configured_staff_ids = {e.staff_id for e in current_entitlements}
    missing_ent_staff = [
        s
        for s in all_staff
        if s.employment_status == EmploymentStatus.ACTIVE and s.id not in configured_staff_ids
    ]
    if missing_ent_staff:
        findings.append(
            {
                "finding_id": f"missing-entitlements-{department or 'all'}",
                "category": "MISSING_LEAVE_ENTITLEMENTS",
                "classification": "MISSING_INFORMATION",
                "severity": "LOW",
                "department": department or (depts[0] if len(depts) == 1 else "All Authorized"),
                "relevant_dates": [today.isoformat()],
                "explanation": f"{len(missing_ent_staff)} active staff member(s) have no {today.year} leave entitlement configured; leave balances cannot be assumed.",
                "supporting_records": [f"staff:{s.staff_code}" for s in missing_ent_staff[:5]],
                "policy_citations": [],
                "recommended_action": "Configure applicable leave entitlements or note that balances are unconfigured.",
                "requires_manager_approval": False,
                "resolution_status": "OPEN",
            }
        )

    # 8. Department coverage shortage check on upcoming days
    for dept in depts:
        active_dept_staff = [
            s
            for s in all_staff
            if s.department == dept and s.employment_status == EmploymentStatus.ACTIVE
        ]
        ready_dept_staff = [
            s
            for s in active_dept_staff
            if readiness_by_staff.get(s.id) and readiness_by_staff[s.id].overall_status == "READY"
        ]
        dept_shifts = [sh for sh in upcoming_shifts if sh.department == dept]
        by_date: dict[date, list[Shift]] = {}
        for sh in dept_shifts:
            by_date.setdefault(sh.shift_date, []).append(sh)
        for d_val, day_shifts in sorted(by_date.items()):
            on_leave_ids = {
                lv.staff_id for lv in approved_leaves if lv.start_date <= d_val <= lv.end_date
            }
            available_ready = [s for s in ready_dept_staff if s.id not in on_leave_ids]
            if len(day_shifts) > len(available_ready):
                findings.append(
                    {
                        "finding_id": f"coverage-gap-{dept}-{d_val.isoformat()}",
                        "category": "DEPARTMENT_COVERAGE_SHORTAGE",
                        "classification": "POTENTIAL_RISK",
                        "severity": "HIGH" if len(available_ready) == 0 else "MEDIUM",
                        "department": dept,
                        "relevant_dates": [d_val.isoformat()],
                        "explanation": f"{dept} has {len(day_shifts)} shift(s) on {d_val.isoformat()} but only {len(available_ready)} READY active staff not on approved leave.",
                        "supporting_records": [f"shift:{s.id}" for s in day_shifts[:4]],
                        "policy_citations": sched_policy_cites,
                        "recommended_action": "Simulate staffing alternatives in What-If Simulator or verify pending staff credentials.",
                        "requires_manager_approval": True,
                        "resolution_status": "OPEN",
                    }
                )

    sev_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda f: (sev_rank.get(f["severity"], 3), f["category"]))

    return {
        "department": department or "All Authorized",
        "horizon_days": horizon_days,
        "calculated_at": now,
        "total_findings": len(findings),
        "high_severity_count": sum(1 for f in findings if f["severity"] == "HIGH"),
        "confirmed_conflicts_count": sum(
            1 for f in findings if f["classification"] == "CONFIRMED_CONFLICT"
        ),
        "findings": findings,
    }


def compute_department_readiness_score(
    db: Session,
    *,
    department: str | None = None,
    horizon_days: int = 7,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    today = now.date()
    horizon_end = today + timedelta(days=horizon_days)

    staff_stmt = select(StaffProfile)
    if department:
        staff_stmt = staff_stmt.where(StaffProfile.department == department)
    staff_list = list(db.scalars(staff_stmt).all())
    active_staff = [s for s in staff_list if s.employment_status == EmploymentStatus.ACTIVE]
    inactive_count = len(staff_list) - len(active_staff)

    ready_staff_ids: set[int] = set()
    for st in active_staff:
        if compute_staff_readiness(db, st, as_of_date=today).overall_status == "READY":
            ready_staff_ids.add(st.id)

    shifts_stmt = select(Shift).where(
        Shift.shift_date >= today,
        Shift.shift_date <= horizon_end,
        Shift.status != ShiftStatus.CANCELLED,
    )
    if department:
        shifts_stmt = shifts_stmt.where(Shift.department == department)
    upcoming_shifts = list(db.scalars(shifts_stmt).all())

    active_ids = {s.id for s in active_staff}
    approved_leaves = (
        list(
            db.scalars(
                select(LeaveRequest).where(
                    LeaveRequest.staff_id.in_(active_ids),
                    LeaveRequest.status == RequestDecisionStatus.APPROVED,
                    LeaveRequest.end_date >= today,
                    LeaveRequest.start_date <= horizon_end,
                )
            ).all()
        )
        if active_ids
        else []
    )

    covered_ready_shifts = 0
    leave_conflicted_shifts = 0
    for sh in upcoming_shifts:
        on_leave = any(
            lv.staff_id == sh.staff_id and lv.start_date <= sh.shift_date <= lv.end_date
            for lv in approved_leaves
        )
        if on_leave:
            leave_conflicted_shifts += 1
        if sh.staff_id in ready_staff_ids and not on_leave:
            covered_ready_shifts += 1

    risk_data = analyze_workforce_risks(db, department=department, horizon_days=horizon_days)
    pending_count = sum(1 for f in risk_data["findings"] if f["category"] == "APPROVAL_BOTTLENECK")

    missing_data: list[str] = []
    if not active_staff:
        missing_data.append("No active staff profiles found in scope.")
    if not upcoming_shifts:
        missing_data.append(f"No upcoming scheduled shifts in the next {horizon_days} days.")

    cred_ratio = (len(ready_staff_ids) / len(active_staff)) if active_staff else 0.0
    cov_ratio = (covered_ready_shifts / len(upcoming_shifts)) if upcoming_shifts else 1.0
    conflict_ratio = (
        max(0.0, 1.0 - (leave_conflicted_shifts / len(upcoming_shifts))) if upcoming_shifts else 1.0
    )
    hygiene_ratio = max(0.0, 1.0 - 0.1 * pending_count)

    score = round(
        100.0
        * (0.40 * cred_ratio + 0.30 * cov_ratio + 0.15 * conflict_ratio + 0.15 * hygiene_ratio),
        1,
    )
    if not active_staff:
        score = 0.0

    return {
        "department": department or "All Authorized",
        "score": score,
        "calculated_at": now,
        "horizon_days": horizon_days,
        "methodology": (
            "Weighted deterministic formula: 40% active staff credential readiness + "
            "30% upcoming shift coverage by READY staff + 15% conflict-free leave alignment + "
            "15% approval hygiene. Indicator only; does not imply legal or regulatory certification."
        ),
        "contributing_factors": {
            "active_staff_count": len(active_staff),
            "inactive_staff_count": inactive_count,
            "ready_active_staff_count": len(ready_staff_ids),
            "upcoming_shifts_count": len(upcoming_shifts),
            "covered_ready_shifts_count": covered_ready_shifts,
            "leave_conflicted_shifts_count": leave_conflicted_shifts,
            "high_severity_risks_count": risk_data["high_severity_count"],
        },
        "missing_data": missing_data,
    }


def generate_daily_workforce_brief(
    db: Session,
    *,
    actor: StaffProfile,
    department: str | None = None,
) -> dict[str, Any]:
    scoped_dept = actor.department if actor.role.value == "MANAGER" else department
    risks = analyze_workforce_risks(db, department=scoped_dept, horizon_days=7)
    readiness = compute_department_readiness_score(db, department=scoped_dept, horizon_days=7)
    top_actions = []
    seen_actions: set[str] = set()
    for f in risks["findings"]:
        act = f["recommended_action"]
        if act not in seen_actions:
            seen_actions.add(act)
            top_actions.append(act)
        if len(top_actions) >= 5:
            break

    return {
        "department": scoped_dept or "All Authorized",
        "generated_at": datetime.now(UTC),
        "readiness_score": readiness["score"],
        "critical_risks_count": risks["high_severity_count"],
        "confirmed_conflicts_count": risks["confirmed_conflicts_count"],
        "total_findings": risks["total_findings"],
        "top_findings": risks["findings"][:6],
        "recommended_next_actions": top_actions,
        "missing_data": readiness["missing_data"],
    }
