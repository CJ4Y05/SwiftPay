from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from .audit import client_ip, log
from .models import AuditLog


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    log(user, AuditLog.Action.LOGIN, ip=client_ip(request))


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        log(user, AuditLog.Action.LOGOUT, ip=client_ip(request))


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    # Record the username that was tried. The password is never stored.
    tried = str(credentials.get("username", ""))
    log(None, AuditLog.Action.LOGIN_FAILED, reference=tried, ip=client_ip(request))