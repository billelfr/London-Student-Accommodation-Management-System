def notify(user, subject, body):
    """Persist an in-app notification message for the recipient user."""
    if user is None or not getattr(user, "pk", None):
        return None
    from apps.operations.models import Message

    return Message.objects.create(
        recipient=user,
        subject=str(subject)[:200],
        body=str(body),
    )




def log_action(user, action, obj, details=None):
    from apps.operations.models import AuditLog

    entity = obj._meta.label_lower if hasattr(obj, "_meta") else type(obj).__name__
    entity_id = getattr(obj, "pk", None)
    return AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=details,
    )
