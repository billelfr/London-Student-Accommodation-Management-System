from .models import Message


def unread_messages_count(request):
    """Expose unread inbox count globally so the portal sidebar badge stays live."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        count = Message.objects.filter(recipient=user, read_at__isnull=True).count()
        return {"unread_messages_count": count}
    return {"unread_messages_count": 0}
