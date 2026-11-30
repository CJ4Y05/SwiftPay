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

def client_ip(request):
    """The address the request came from, or None."""
    if request is None:
        return None
    ip = request.META.get("REMOTE_ADDR")
    # Through a Cloudflare tunnel the connection arrives from this computer,
    # and Cloudflare puts the real visitor address in this header.
    if ip in ("127.0.0.1", "::1"):
        real = request.META.get("HTTP_CF_CONNECTING_IP")
        if real:
            return real.strip()
    return ip