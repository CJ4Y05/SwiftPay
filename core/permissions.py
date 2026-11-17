from functools import wraps

from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Allow only users with one of these roles. Superusers always pass."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if user.is_superuser or user.role in roles:
                return view(request, *args, **kwargs)
            raise PermissionDenied

        return wrapper

    return decorator