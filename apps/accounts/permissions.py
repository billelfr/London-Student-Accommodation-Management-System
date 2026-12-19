from django.core.exceptions import PermissionDenied
from django.contrib.auth.views import redirect_to_login
from functools import wraps


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())

            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)

            role = getattr(request.user, "role", None)
            if role is None or role.name not in roles:
                raise PermissionDenied

            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator
