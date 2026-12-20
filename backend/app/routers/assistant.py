from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StaffProfile, StaffRole
from app.schemas import (
    AssistantConfirmRequest,
    AssistantConfirmResponse,
    AssistantQueryRequest,
    AssistantQueryResponse,
    AssistantToolInfoOut,
    AssistantWorkspaceOut,
)
from app.security import get_current_user
from app.services.agent_orchestrator import (
    build_assistant_workspace,
    confirm_agent_proposal,
    run_agent_workflow,
)

router = APIRouter(prefix="/api/assistant", tags=["Workforce Assistant"])

_TOOL_CATALOG: list[tuple[str, str, set[StaffRole]]] = [
    (
        "search_authorized_policies",
        "Search authorized workplace policies with role and department filtering.",
        {StaffRole.STAFF, StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_my_schedule",
        "Retrieve your own upcoming and recent scheduled shifts.",
        {StaffRole.STAFF, StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_my_leave",
        "Retrieve your own leave balances and leave requests.",
        {StaffRole.STAFF, StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_my_timesheets",
        "Retrieve your own timesheet submissions and review statuses.",
        {StaffRole.STAFF, StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_authorized_shift_changes",
        "Retrieve your shift-change requests (or department requests for managers).",
        {StaffRole.STAFF, StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_manager_approval_summary",
        "Retrieve department pending approvals, overlaps, and readiness counts (Manager/Admin).",
        {StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_credential_readiness",
        "Retrieve credential readiness status for yourself or an authorized department member.",
        {StaffRole.STAFF, StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "run_workforce_risk_radar",
        "Analyze department operational risks, expiring credentials, coverage gaps, and readiness score (Manager/Admin).",
        {StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "run_what_if_simulation",
        "Simulate hypothetical unavailability, leave, or capacity changes without modifying production data (Manager/Admin).",
        {StaffRole.MANAGER, StaffRole.ADMIN},
    ),
    (
        "get_recent_audit_history",
        "Retrieve recent department-scoped audit trail events (Manager/Admin).",
        {StaffRole.MANAGER, StaffRole.ADMIN},
    ),
]


@router.get("/workspace", response_model=AssistantWorkspaceOut)
def get_assistant_workspace(
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantWorkspaceOut:
    data = build_assistant_workspace(db, actor=current_user)
    return AssistantWorkspaceOut.model_validate(data)


@router.get("/tools", response_model=list[AssistantToolInfoOut])
def list_assistant_tools(
    current_user: StaffProfile = Depends(get_current_user),
) -> list[AssistantToolInfoOut]:
    return [
        AssistantToolInfoOut(
            name=name,
            description=description,
            authorized=current_user.role in allowed_roles,
        )
        for name, description, allowed_roles in _TOOL_CATALOG
    ]


@router.post("/query", response_model=AssistantQueryResponse)
def query_assistant(
    payload: AssistantQueryRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantQueryResponse:
    if payload.workflow == "manager_decision_support" and current_user.role not in {
        StaffRole.MANAGER,
        StaffRole.ADMIN,
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager decision-support workflow requires Manager or Admin role.",
        )
    result = run_agent_workflow(
        db,
        actor=current_user,
        workflow=payload.workflow,
        query=payload.query,
    )
    return AssistantQueryResponse.model_validate(result.model_dump())


@router.post("/proposals/{proposal_uid}/confirm", response_model=AssistantConfirmResponse)
def confirm_proposal(
    proposal_uid: str,
    payload: AssistantConfirmRequest,
    current_user: StaffProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantConfirmResponse:
    res = confirm_agent_proposal(
        db,
        actor=current_user,
        proposal_uid=proposal_uid,
        confirmed=payload.confirmed,
    )
    return AssistantConfirmResponse.model_validate(res)
