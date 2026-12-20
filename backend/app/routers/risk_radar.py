from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StaffProfile, StaffRole
from app.schemas import (
    DailyWorkforceBriefOut,
    DepartmentReadinessScoreOut,
    RiskRadarReportOut,
    WhatIfSimulationRequest,
    WhatIfSimulationResponse,
)
from app.security import require_roles
from app.services.risk_radar import (
    analyze_workforce_risks,
    compute_department_readiness_score,
    generate_daily_workforce_brief,
)
from app.services.simulator import run_what_if_simulation

router = APIRouter(prefix="/api/risk-radar", tags=["Workforce Risk Radar & Simulator"])


def _resolve_authorized_department(actor: StaffProfile, requested: str | None) -> str | None:
    req = requested.strip() if requested else None
    if actor.role == StaffRole.MANAGER:
        if req and req != actor.department:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Managers can only access Risk Radar for their own department.",
            )
        return actor.department
    return req


@router.get("/findings", response_model=RiskRadarReportOut)
def get_risk_radar_findings(
    department: str | None = Query(default=None),
    horizon_days: int = Query(default=14, ge=1, le=60),
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> RiskRadarReportOut:
    dept = _resolve_authorized_department(current_user, department)
    data = analyze_workforce_risks(db, department=dept, horizon_days=horizon_days)
    return RiskRadarReportOut.model_validate(data)


@router.get("/readiness-score", response_model=DepartmentReadinessScoreOut)
def get_department_readiness_score(
    department: str | None = Query(default=None),
    horizon_days: int = Query(default=7, ge=1, le=60),
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DepartmentReadinessScoreOut:
    dept = _resolve_authorized_department(current_user, department)
    data = compute_department_readiness_score(db, department=dept, horizon_days=horizon_days)
    return DepartmentReadinessScoreOut.model_validate(data)


@router.get("/brief", response_model=DailyWorkforceBriefOut)
def get_daily_workforce_brief(
    department: str | None = Query(default=None),
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> DailyWorkforceBriefOut:
    dept = _resolve_authorized_department(current_user, department)
    data = generate_daily_workforce_brief(db, actor=current_user, department=dept)
    return DailyWorkforceBriefOut.model_validate(data)


@router.post("/simulate", response_model=WhatIfSimulationResponse)
def simulate_workforce_scenario(
    payload: WhatIfSimulationRequest,
    current_user: StaffProfile = Depends(require_roles(StaffRole.MANAGER, StaffRole.ADMIN)),
    db: Session = Depends(get_db),
) -> WhatIfSimulationResponse:
    dept = _resolve_authorized_department(current_user, payload.department)
    data = run_what_if_simulation(
        db,
        actor=current_user,
        scenario_type=payload.scenario_type,
        department=dept,
        staff_ids=payload.staff_ids,
        shift_id=payload.shift_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        new_start_at=payload.new_start_at,
        new_end_at=payload.new_end_at,
        capacity_reduction_count=payload.capacity_reduction_count,
    )
    return WhatIfSimulationResponse.model_validate(data)
