import hashlib
import hmac
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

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