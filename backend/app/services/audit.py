import uuid
from fastapi import Request
from sqlalchemy.orm import Session

from app.core.security import hash_ip
from app.db.models.audit import AccessAuditLog


def log_audit(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    request: Request | None = None,
    status: str = "success",
) -> None:
    """Record security-sensitive actions without storing sensitive PHI content."""
    client_ip = request.client.host if request and request.client else None
    entry = AccessAuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_hash=hash_ip(client_ip),
        status=status,
    )
    db.add(entry)
    db.commit()
