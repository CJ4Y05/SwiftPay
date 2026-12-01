from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        MANAGER = "manager", "Manager"
        CASHIER = "cashier", "Cashier"
        AUDITOR = "auditor", "Auditor"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CASHIER,
    )

    pin_hash = models.CharField(max_length=128, blank=True)
    

    def __str__(self):
        return f"{self.username} ({self.role})"


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    sku = models.CharField(max_length=50, unique=True)
    barcode = models.CharField(max_length=50, blank=True)
    name = models.CharField(max_length=150)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products"
    )
    price = models.DecimalField(max_digits=10, decimal_places=2)
    reorder_level = models.PositiveIntegerField(default=10)
    expiry_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    @property
    def stock(self):
        total = self.movements.aggregate(total=models.Sum("quantity"))["total"]
        return total or 0

    @property
    def is_low_stock(self):
        return self.stock <= self.reorder_level


class StockMovement(models.Model):
    class Reason(models.TextChoices):
        RESTOCK = "restock", "Restock"
        SALE = "sale", "Sale"
        RETURN = "return", "Customer return"
        DAMAGED = "damaged", "Damaged"
        EXPIRED = "expired", "Expired"
        COUNT = "count", "Stock count adjustment"

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="movements"
    )
    quantity = models.IntegerField(help_text="Positive adds stock, negative removes")
    reason = models.CharField(max_length=20, choices=Reason.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="movements"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.product.name}: {self.quantity:+d} ({self.reason})"


class Sale(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "completed", "Completed"
        VOIDED = "voided", "Voided"
        REFUNDED = "refunded", "Refunded"

    # Filled in by the checkout logic right after the sale is saved (Step B5)
    receipt_no = models.CharField(
        max_length=20, unique=True, null=True, blank=True, editable=False
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales"
    )
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    vat = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.COMPLETED
    )
    receipt_hash = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.receipt_no or 'unsaved'} · ₱{self.total}"


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="sale_items"
    )
    quantity = models.PositiveIntegerField()
    # Copied from the product at the time of sale, so later price changes
    # never alter old receipts
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

    @property
    def line_total(self):
        return self.quantity * self.unit_price

    def __str__(self):
        return f"{self.quantity} × {self.product.name}"


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        EWALLET = "ewallet", "E-wallet"
        CARD = "card", "Card"

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="payments")
    method = models.CharField(max_length=20, choices=Method.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Transaction reference only. Never store card numbers or CVV.
    reference = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.get_method_display()} ₱{self.amount}"
    
class AuditQuerySet(models.QuerySet):
    """Blocks bulk edits and deletes, so the log can only grow."""

    def update(self, **kwargs):
        raise PermissionError("The audit log cannot be edited.")

    def delete(self):
        raise PermissionError("The audit log cannot be deleted.")


class AuditLog(models.Model):
    class Action(models.TextChoices):
        LOGIN = "login", "Signed in"
        LOGIN_FAILED = "login_failed", "Failed sign-in"
        LOGIN_LOCKED = "login_locked", "Sign-in locked"
        LOGOUT = "logout", "Signed out"
        SALE_COMPLETED = "sale_completed", "Sale completed"
        SALE_VOIDED = "sale_voided", "Sale voided"
        SALE_REFUNDED = "sale_refunded", "Sale refunded"
        VOID_REQUESTED = "void_requested", "Void requested"
        REFUND_REQUESTED = "refund_requested", "Refund requested"
        REQUEST_REJECTED = "request_rejected", "Request rejected"
        PIN_CHANGED = "pin_changed", "Approval PIN changed"
        PIN_FAILED = "pin_failed", "Wrong approval PIN"
        PRODUCT_ADDED = "product_added", "Product added"
        PRODUCT_EDITED = "product_edited", "Product edited"
        PRICE_CHANGED = "price_changed", "Price changed"
        STOCK_CHANGED = "stock_changed", "Stock changed"
        USER_ADDED = "user_added", "User added"
        USER_ROLE_CHANGED = "user_role_changed", "User role updated"
        SETTINGS_CHANGED = "settings_changed", "Settings changed"
        USER_DEACTIVATED = "user_deactivated", "User deactivated"
        USER_REACTIVATED = "user_reactivated", "User reactivated"
        PASSWORD_RESET = "password_reset", "Password reset"
        RECEIPT_REPRINTED = "receipt_reprinted", "Receipt reprinted"

    # Empty for a failed sign-in by someone who isn't a user
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    username = models.CharField(max_length=150, blank=True)  # kept even if the user changes
    action = models.CharField(max_length=30, choices=Action.choices)
    reference = models.CharField(max_length=200, blank=True)
    details = models.CharField(max_length=500, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("The audit log cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("The audit log cannot be deleted.")

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} · {self.username or '—'} · {self.action}"

class VoidRefund(models.Model):
    class Kind(models.TextChoices):
        VOID = "void", "Void"
        REFUND = "refund", "Refund"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="requests")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    reason = models.CharField(max_length=300)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requests_made"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="requests_decided",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    restocked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # A sale can have only one request waiting at a time
            models.UniqueConstraint(
                fields=["sale"],
                condition=models.Q(status="pending"),
                name="one_pending_request_per_sale",
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()} for {self.sale.receipt_no} ({self.status})"

class StoreSettings(models.Model):
    """One row only: the store's details, printed on receipts."""

    store_name = models.CharField(max_length=100, default="SwiftPay Store")
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    tin = models.CharField("TIN", max_length=30, blank=True)
    receipt_footer = models.CharField(
        max_length=200, default="Thank you for shopping with us!", blank=True
    )

    class Meta:
        verbose_name_plural = "store settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # always the same single row
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

class ConsultationRequest(models.Model):
    """A visitor without an account asking CF Solutions for a demo or consultation."""

    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    business_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    preferred_date = models.DateField(null=True, blank=True)
    message = models.TextField(
        "What would you like to see?", max_length=1000, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    contacted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} <{self.email}>"
