from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, StaffCredential, StaffProfile, StaffRole
from app.schemas import AuditLogOut
from app.security import require_roles

router = APIRouter(prefix="/api/audit", tags=["Audit Trail"])


@router.get("", response_model=list[AuditLogOut])
def list_audit_logs(
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: StaffProfile = Depends(require_roles(StaffRole.ADMIN, StaffRole.MANAGER)),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)

    rows = db.scalars(stmt).all()
    if current_user.role == StaffRole.MANAGER:
        dept_staff_ids = set(
            db.scalars(
                select(StaffProfile.id).where(StaffProfile.department == current_user.department)
            ).all()
        )
        dept_cred_ids = {
            str(cid)
            for cid in db.scalars(
                select(StaffCredential.id).where(StaffCredential.staff_id.in_(dept_staff_ids))
            ).all()
        }
        dept_staff_str_ids = {str(sid) for sid in dept_staff_ids}
        rows = [
            row
            for row in rows
            if (row.entity_type == "staff_credential" and row.entity_id in dept_cred_ids)
            or (row.entity_type == "staff_profile" and row.entity_id in dept_staff_str_ids)
        ]

    return [AuditLogOut.model_validate(row) for row in rows]
