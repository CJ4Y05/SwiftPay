from .models import AuditLog


def client_ip(request):
    """The address the request came from, or None."""
    return request.META.get("REMOTE_ADDR") if request is not None else None


def log(user, action, reference="", details="", ip=None, username=""):
    """Add one entry to the audit log."""
    known = user is not None and user.is_authenticated
    AuditLog.objects.create(
        user=user if known else None,
        username=user.username if known else username,
        action=action,
        reference=reference[:200],
        details=details[:500],
        ip=ip or None,
    )