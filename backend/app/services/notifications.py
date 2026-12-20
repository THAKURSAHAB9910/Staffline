from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import EmploymentStatus, Notification, StaffProfile, StaffRole


def create_notification(
    db: Session,
    *,
    recipient_id: int,
    event_type: str,
    title: str,
    message: str,
    entity_type: str,
    entity_id: str | int,
    dedupe_key: str | None = None,
) -> Notification | None:
    """Create an in-app notification within the current transaction, deduplicating retries."""
    if dedupe_key:
        existing = db.scalar(select(Notification).where(Notification.dedupe_key == dedupe_key))
        if existing is not None:
            return existing

    note = Notification(
        recipient_id=recipient_id,
        event_type=event_type,
        title=title[:200],
        message=message[:1000],
        entity_type=entity_type,
        entity_id=str(entity_id),
        dedupe_key=dedupe_key,
        is_read=False,
    )
    db.add(note)
    return note


def notify_department_managers(
    db: Session,
    *,
    department: str,
    exclude_staff_id: int | None,
    event_type: str,
    title: str,
    message: str,
    entity_type: str,
    entity_id: str | int,
    dedupe_prefix: str,
) -> None:
    managers = db.scalars(
        select(StaffProfile).where(
            StaffProfile.role == StaffRole.MANAGER,
            func.lower(StaffProfile.department) == department.strip().lower(),
            StaffProfile.employment_status.in_(
                [EmploymentStatus.ACTIVE, EmploymentStatus.ON_LEAVE]
            ),
        )
    ).all()
    for mgr in managers:
        if exclude_staff_id is not None and mgr.id == exclude_staff_id:
            continue
        create_notification(
            db,
            recipient_id=mgr.id,
            event_type=event_type,
            title=title,
            message=message,
            entity_type=entity_type,
            entity_id=entity_id,
            dedupe_key=f"{dedupe_prefix}:mgr:{mgr.id}",
        )
