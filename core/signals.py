from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from .audit import client_ip, log
from .models import AuditLog
from django.contrib import messages


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    log(user, AuditLog.Action.LOGIN, ip=client_ip(request))
    if request is not None:
        name = user.get_full_name() or user.username
        messages.success(
            request, f"Welcome back, {name}.", extra_tags="popup", fail_silently=True
        )


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        log(user, AuditLog.Action.LOGOUT, ip=client_ip(request))


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    # Record the username that was tried. The password is never stored.
    tried = str(credentials.get("username", ""))
    log(None, AuditLog.Action.LOGIN_FAILED, reference=tried, ip=client_ip(request))