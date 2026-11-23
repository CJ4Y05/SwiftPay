from .models import User

ADMIN = User.Role.ADMIN
MANAGER = User.Role.MANAGER
CASHIER = User.Role.CASHIER
AUDITOR = User.Role.AUDITOR


def nav_access(request):
    """Which sidebar links the signed-in user should see."""
    user = request.user
    if not user.is_authenticated:
        return {}

    def allowed(*roles):
        return user.is_superuser or user.role in roles

    return {
        "nav": {
            "dashboard": allowed(ADMIN, MANAGER, AUDITOR),
            "checkout": allowed(ADMIN, MANAGER, CASHIER),
            "products": allowed(ADMIN, MANAGER, AUDITOR),
            "inventory": True,
            "transactions": True,
            "receipts": True,
            "voids": True,
            "users": allowed(ADMIN),
            "audit": allowed(ADMIN, AUDITOR),
            "settings": True,
        }
    }