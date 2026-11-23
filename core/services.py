import hashlib
import hmac
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from datetime import timedelta

from django.contrib.auth.hashers import check_password
from django.utils import timezone

from django.conf import settings
from django.db import IntegrityError, transaction

from .audit import log
from .models import (
    AuditLog,
    Payment,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    User,
    VoidRefund,
)

VAT_RATE = Decimal("0.12")  # prices already include VAT
CENT = Decimal("0.01")


class CheckoutError(Exception):
    """A sale could not be completed. The message is safe to show the cashier."""


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def make_receipt_hash(sale):
    """Fingerprint of a receipt, made with the project's secret key."""
    lines = "|".join(
        f"{item.product_id}:{item.quantity}:{item.unit_price}"
        for item in sale.items.order_by("id")
    )
    payload = (
        f"{sale.receipt_no}|{sale.created_at.isoformat()}|{sale.cashier_id}|"
        f"{sale.subtotal}|{sale.discount}|{sale.vat}|{sale.total}|{lines}"
    )
    return hmac.new(
        settings.SECRET_KEY.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()


def receipt_is_valid(sale):
    """True if the sale still matches the fingerprint made when it was saved."""
    return hmac.compare_digest(sale.receipt_hash, make_receipt_hash(sale))


@transaction.atomic
def create_sale(cashier, cart, payments, discount=0, ip=None):
    """
    Save one sale. Returns (sale, change).

    cart:     [{"product_id": 1, "quantity": 2}, ...]
    payments: [{"method": "cash", "amount": "200.00", "reference": ""}, ...]
    """
    # 1. Merge the cart into {product_id: quantity}
    wanted = {}
    for item in cart:
        try:
            pid, quantity = int(item["product_id"]), int(item["quantity"])
        except (KeyError, TypeError, ValueError):
            raise CheckoutError("The order contains an invalid item.")
        if quantity <= 0:
            raise CheckoutError("Quantities must be at least 1.")
        wanted[pid] = wanted.get(pid, 0) + quantity
    if not wanted:
        raise CheckoutError("The order is empty.")

    # 2. Lock these products so two cashiers can't sell the last item at once,
    #    then make sure there is enough stock
    products = {
        p.pk: p
        for p in Product.objects.select_for_update().filter(
            pk__in=list(wanted), active=True
        )
    }
    for pid, quantity in wanted.items():
        product = products.get(pid)
        if product is None:
            raise CheckoutError("A product in the order was not found.")
        if product.stock < quantity:
            raise CheckoutError(f"Not enough stock for {product.name}.")

    # 3. Totals. Prices include VAT, so VAT is the tax part of the total.
    subtotal = money(sum(products[pid].price * qty for pid, qty in wanted.items()))
    discount = money(discount)
    if discount < 0 or discount > subtotal:
        raise CheckoutError("Invalid discount.")
    total = subtotal - discount
    vat = money(total * VAT_RATE / (1 + VAT_RATE))

    # 4. Payments
    cleaned = []
    for p in payments:
        method = p.get("method")
        if method not in Payment.Method.values:
            raise CheckoutError("Unknown payment method.")
        try:
            amount = money(p["amount"])
        except (KeyError, TypeError, InvalidOperation):
            raise CheckoutError("Invalid payment amount.")
        if amount <= 0:
            raise CheckoutError("Payment amounts must be more than zero.")
        cleaned.append(
            {"method": method, "amount": amount, "reference": p.get("reference", "")}
        )
    if not cleaned:
        raise CheckoutError("No payment was given.")

    paid = sum(p["amount"] for p in cleaned)
    if paid < total:
        raise CheckoutError("Payment is less than the total.")

    change = paid - total
    if change > 0:
        cash = next((p for p in cleaned if p["method"] == "cash"), None)
        if cash is None or cash["amount"] < change:
            raise CheckoutError("Only cash can be given back as change.")
        cash["amount"] -= change  # record only the part that paid for the sale

    # 5. Save the sale and give it a receipt number
    sale = Sale.objects.create(
        cashier=cashier, subtotal=subtotal, discount=discount, vat=vat, total=total
    )
    sale.receipt_no = f"SP-{sale.pk:06d}"

    # 6. Items at today's price, and stock deducted for each
    for pid, quantity in wanted.items():
        product = products[pid]
        SaleItem.objects.create(
            sale=sale, product=product, quantity=quantity, unit_price=product.price
        )
        StockMovement.objects.create(
            product=product,
            quantity=-quantity,
            reason=StockMovement.Reason.SALE,
            user=cashier,
        )

    # 7. Payments, then the fingerprint
    for p in cleaned:
        Payment.objects.create(sale=sale, **p)

    sale.receipt_hash = make_receipt_hash(sale)
    sale.save(update_fields=["receipt_no", "receipt_hash"])

    sale.receipt_hash = make_receipt_hash(sale)
    sale.save(update_fields=["receipt_no", "receipt_hash"])

    log(
        cashier,
        AuditLog.Action.SALE_COMPLETED,
        reference=sale.receipt_no,
        details=f"Total ₱{total:,.2f}",
        ip=ip,
    )
    return sale, change

    

class StockError(Exception):
    """A stock change was refused. The message is safe to show."""


ADD_REASONS = (StockMovement.Reason.RESTOCK, StockMovement.Reason.RETURN)
REMOVE_REASONS = (StockMovement.Reason.DAMAGED, StockMovement.Reason.EXPIRED)


@transaction.atomic
def record_stock_change(user, product_id, reason, quantity, ip=None):
    """Add or remove stock. quantity is always positive; the reason sets the direction."""
    if reason not in ADD_REASONS + REMOVE_REASONS:
        raise StockError("That reason cannot be used here.")
    if quantity <= 0:
        raise StockError("Quantity must be at least 1.")

    try:
        product = Product.objects.select_for_update().get(pk=product_id)
    except Product.DoesNotExist:
        raise StockError("Product not found.")

    change = quantity if reason in ADD_REASONS else -quantity
    if change < 0 and product.stock < quantity:
        raise StockError(f"Only {product.stock} in stock. Cannot remove {quantity}.")

    movement = StockMovement.objects.create(
        product=product, quantity=change, reason=reason, user=user
    )
    log(
        user,
        AuditLog.Action.STOCK_CHANGED,
        reference=product.sku,
        details=f"{change:+d} ({movement.get_reason_display()})",
        ip=ip,
    )
    return movement

# ---------- Voids and refunds ----------

class RequestError(Exception):
    """A void or refund request could not be processed. The message is safe to show."""


APPROVER_ROLES = (User.Role.ADMIN, User.Role.MANAGER)


def can_approve(user):
    return user.is_superuser or user.role in APPROVER_ROLES


@transaction.atomic
def request_void_refund(user, sale, kind, reason, ip=None):
    """A cashier (or manager or admin) asks for a void or refund. A manager decides later."""
    reason = (reason or "").strip()
    if kind not in VoidRefund.Kind.values:
        raise RequestError("Choose void or refund.")
    if len(reason) < 3:
        raise RequestError("Please give a reason.")

    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.COMPLETED:
        raise RequestError("Only completed sales can be voided or refunded.")

    try:
        with transaction.atomic():
            req = VoidRefund.objects.create(
                sale=sale, kind=kind, reason=reason[:300], requested_by=user
            )
    except IntegrityError:
        raise RequestError("This sale already has a request waiting for approval.")

    action = (
        AuditLog.Action.VOID_REQUESTED
        if kind == VoidRefund.Kind.VOID
        else AuditLog.Action.REFUND_REQUESTED
    )
    log(user, action, reference=sale.receipt_no, details=reason[:300], ip=ip)
    return req

PIN_MAX_FAILURES = 5
PIN_LOCK_MINUTES = 15


def check_approval_pin(approver, pin, ip=None):
    """Raise RequestError unless this is the approver's correct PIN. Locks after 5 wrong tries."""
    since = timezone.now() - timedelta(minutes=PIN_LOCK_MINUTES)
    recent_failures = AuditLog.objects.filter(
        user=approver, action=AuditLog.Action.PIN_FAILED, created_at__gte=since
    ).count()
    if recent_failures >= PIN_MAX_FAILURES:
        raise RequestError(
            f"Too many wrong PINs. Try again in {PIN_LOCK_MINUTES} minutes."
        )
    if not approver.pin_hash:
        raise RequestError("You have not set an approval PIN yet. Set one in Settings.")
    if not check_password(pin or "", approver.pin_hash):
        log(approver, AuditLog.Action.PIN_FAILED, details="Wrong approval PIN", ip=ip)
        left = PIN_MAX_FAILURES - recent_failures - 1
        raise RequestError(
            "Wrong PIN. " + (f"{left} tries left." if left > 0 else "Locked for 15 minutes.")
        )


def approve_request(approver, request_id, pin, restock=True, ip=None):
    """Approve a void or refund. Needs the approver's PIN."""
    if not can_approve(approver):
        raise RequestError("Only a manager or admin can approve.")

    first = VoidRefund.objects.filter(pk=request_id).first()
    if first is None:
        raise RequestError("Request not found.")
    if first.requested_by_id == approver.pk:
        raise RequestError(
            "You cannot approve your own request. Ask another manager or admin."
        )

    # Outside the transaction, so a wrong try is still recorded
    check_approval_pin(approver, pin, ip)

    with transaction.atomic():
        req = (
            VoidRefund.objects.select_for_update()
            .select_related("sale", "requested_by")
            .get(pk=request_id)
        )
        if req.status != VoidRefund.Status.PENDING:
            raise RequestError("This request was already decided.")

        sale = Sale.objects.select_for_update().get(pk=req.sale_id)
        if sale.status != Sale.Status.COMPLETED:
            raise RequestError("This sale is no longer completed.")

        is_void = req.kind == VoidRefund.Kind.VOID
        sale.status = Sale.Status.VOIDED if is_void else Sale.Status.REFUNDED
        sale.save(update_fields=["status"])

        if restock:
            for item in sale.items.select_related("product"):
                StockMovement.objects.create(
                    product=item.product,
                    quantity=item.quantity,
                    reason=StockMovement.Reason.RETURN,
                    user=approver,
                )

        req.status = VoidRefund.Status.APPROVED
        req.decided_by = approver
        req.decided_at = timezone.now()
        req.restocked = restock
        req.save(update_fields=["status", "decided_by", "decided_at", "restocked"])

        log(
            approver,
            AuditLog.Action.SALE_VOIDED if is_void else AuditLog.Action.SALE_REFUNDED,
            reference=sale.receipt_no,
            details=(
                f"Reason: {req.reason}. Requested by {req.requested_by.username}. "
                f"Stock {'returned' if restock else 'not returned'}."
            ),
            ip=ip,
        )
    return req


@transaction.atomic
def reject_request(approver, request_id, ip=None):
    """Reject a void or refund. No PIN needed."""
    if not can_approve(approver):
        raise RequestError("Only a manager or admin can reject.")

    req = (
        VoidRefund.objects.select_for_update()
        .select_related("sale")
        .filter(pk=request_id)
        .first()
    )
    if req is None:
        raise RequestError("Request not found.")
    if req.status != VoidRefund.Status.PENDING:
        raise RequestError("This request was already decided.")

    req.status = VoidRefund.Status.REJECTED
    req.decided_by = approver
    req.decided_at = timezone.now()
    req.save(update_fields=["status", "decided_by", "decided_at"])

    log(
        approver,
        AuditLog.Action.REQUEST_REJECTED,
        reference=req.sale.receipt_no,
        details=f"{req.get_kind_display()} rejected. Reason given: {req.reason}",
        ip=ip,
    )
    return req