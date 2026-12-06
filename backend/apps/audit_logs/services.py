from decimal import Decimal
import datetime
import uuid

from .models import AuditLog


def _json_safe(value):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return str(value)


def _get_client_ip(request) -> str | None:
    if not request:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_audit_event(
    *,
    actor=None,
    action: str,
    entity_type: str,
    entity_id: str = "",
    description: str,
    before_state: dict | None = None,
    after_state: dict | None = None,
    request=None,
) -> AuditLog:
    """Persist an immutable audit log record safely."""
    resolved_actor = actor
    if resolved_actor is None and request is not None and getattr(request, "user", None) is not None:
        if request.user.is_authenticated:
            resolved_actor = request.user

    return AuditLog.objects.create(
        actor=resolved_actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id or ""),
        description=description,
        before_state=_json_safe(before_state or {}),
        after_state=_json_safe(after_state or {}),
        ip_address=_get_client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:500] if request else ""),
    )
