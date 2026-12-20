def notify(user, subject, body):
    # TODO: Send or queue the notification.
    return None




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
