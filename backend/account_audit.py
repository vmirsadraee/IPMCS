"""Transactional audit of account changes and explicit project access changes."""
from datetime import datetime, timezone
import time

from models import AccountAuditEvent


def record_event(db, *, actor, action, target, project=None, previous=None, current=None):
    """Store only known operation metadata, never credentials or request bodies."""
    db.add(AccountAuditEvent(
        occurred_at=int(time.time()), actor=actor, action=action, target=target,
        project_id=project.id if project is not None else None,
        project_code=project.code if project is not None else None,
        previous=previous, current=current,
    ))


def event_data(row):
    return {
        "id": row.id, "occurred_at": datetime.fromtimestamp(row.occurred_at, timezone.utc).isoformat(),
        "actor": row.actor, "action": row.action, "target": row.target,
        "project_id": row.project_id, "project_code": row.project_code,
        "previous": row.previous, "current": row.current,
    }
