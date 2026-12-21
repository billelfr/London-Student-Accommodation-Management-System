"""View decorators shared across staff apps."""

from functools import wraps

from django.db import transaction


def atomic_post(view):
    """Keep write requests and their audit rows in one transaction, not GETs."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.method == "POST":
            with transaction.atomic():
                return view(request, *args, **kwargs)
        return view(request, *args, **kwargs)

    return wrapped
