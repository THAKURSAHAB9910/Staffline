import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, StaffProfile

logger = logging.getLogger("staffline.audit")


def record_audit_event(
    db: Session,
    *,
    actor: StaffProfile | None,
    action: str,
    entity_type: str,
    entity_id: str | int,
    summary: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable audit record within the caller's transaction."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_email=actor.work_email if actor else "system@staffline.local",
        actor_role=actor.role.value if actor else "SYSTEM",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        summary=summary,
        details_json=json.dumps(details, default=str) if details else None,
    )
    db.add(entry)
    logger.info(
        summary,
        extra={
            "event": action,
            "actor_id": actor.id if actor else None,
            "entity_type": entity_type,
            "entity_id": str(entity_id),
        },
    )
    return entry
