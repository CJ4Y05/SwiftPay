import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from core.models import Product, Sale, User  # noqa: E402
from core.services import CheckoutError, create_sale, receipt_is_valid  # noqa: E402

cashier = User.objects.get(username="cashier1")
coffee = Product.objects.get(sku="DRK-001")

print("--- 1. A real sale ---")
print("Stock before:", coffee.stock)
sale, change = create_sale(
    cashier=cashier,
    cart=[{"product_id": coffee.id, "quantity": 2}],
    payments=[{"method": "cash", "amount": "200.00"}],
)
print(sale.receipt_no, sale.subtotal, sale.vat, sale.total, "change:", change)
print("Stock after:", coffee.stock)
print("Receipt valid:", receipt_is_valid(sale))

print("--- 2. A sale that should be refused ---")
try:
    create_sale(
        cashier,
        [{"product_id": coffee.id, "quantity": 9999}],
        [{"method": "cash", "amount": "999999"}],
    )
except CheckoutError as e:
    print("Refused:", e)
print("Stock unchanged:", coffee.stock)

print("--- 3. Tampering is caught ---")
original_total = sale.total
Sale.objects.filter(pk=sale.pk).update(total=1)  # simulate editing the database
sale.refresh_from_db()
print("Valid after tampering:", receipt_is_valid(sale))
Sale.objects.filter(pk=sale.pk).update(total=original_total)  # put it back
sale.refresh_from_db()
print("Valid after restoring:", receipt_is_valid(sale))