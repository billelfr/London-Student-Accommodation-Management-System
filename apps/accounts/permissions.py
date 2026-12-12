from django.core.exceptions import PermissionDenied
from functools import wraps


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                raise PermissionDenied

            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)

            role = getattr(request.user, "role", None)
            if role is None or role.name not in roles:
                raise PermissionDenied

            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator
