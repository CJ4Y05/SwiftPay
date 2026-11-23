from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AuditLog, Category, Product, Sale, StockMovement, StoreSettings, User
from .services import create_sale


class ReceiptTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = User.objects.create_user("boss", password="x12345678", role="admin")
        cls.cashier = User.objects.create_user("clerk", password="x12345678", role="cashier")
        cls.other = User.objects.create_user("clerk2", password="x12345678", role="cashier")
        category = Category.objects.create(name="Test")
        product = Product.objects.create(
            sku="T-1", name="Thing", category=category, price=Decimal("50.00")
        )
        StockMovement.objects.create(product=product, quantity=20, reason="restock", user=cls.boss)
        cart = [{"product_id": product.id, "quantity": 1}]
        pay = [{"method": "cash", "amount": "50"}]
        cls.mine, _ = create_sale(cls.cashier, cart, pay)
        cls.theirs, _ = create_sale(cls.other, cart, pay)

    def test_fresh_receipt_by_its_cashier_is_an_original(self):
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("receipt", args=[self.mine.pk]))
        self.assertNotContains(page, "DUPLICATE COPY")
        self.assertFalse(AuditLog.objects.filter(action="receipt_reprinted").exists())

    def test_old_receipt_is_a_logged_copy(self):
        Sale.objects.filter(pk=self.mine.pk).update(
            created_at=timezone.now() - timedelta(hours=2)
        )
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("receipt", args=[self.mine.pk]))
        self.assertContains(page, "DUPLICATE COPY")
        self.assertTrue(
            AuditLog.objects.filter(
                action="receipt_reprinted", reference=self.mine.receipt_no
            ).exists()
        )

    def test_someone_else_opening_a_fresh_receipt_gets_a_copy(self):
        self.client.force_login(self.boss)
        page = self.client.get(reverse("receipt", args=[self.mine.pk]))
        self.assertContains(page, "DUPLICATE COPY")

    def test_cashier_cannot_open_another_cashiers_receipt(self):
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("receipt", args=[self.theirs.pk]))
        self.assertEqual(page.status_code, 404)

    def test_voided_receipt_is_marked(self):
        Sale.objects.filter(pk=self.mine.pk).update(status="voided")
        self.client.force_login(self.boss)
        page = self.client.get(reverse("receipt", args=[self.mine.pk]))
        self.assertContains(page, "VOIDED")

    def test_receipt_shows_the_store_name(self):
        store = StoreSettings.load()
        store.store_name = "Mang Tomas Store"
        store.save()
        self.client.force_login(self.boss)
        page = self.client.get(reverse("receipt", args=[self.mine.pk]))
        self.assertContains(page, "Mang Tomas Store")

    def test_only_admin_can_change_store_details(self):
        data = {
            "form": "store", "store_name": "New Name", "address": "",
            "phone": "", "tin": "", "receipt_footer": "Hi",
        }
        self.client.force_login(self.cashier)
        self.client.post(reverse("settings"), data)
        self.assertNotEqual(StoreSettings.load().store_name, "New Name")

        self.client.force_login(self.boss)
        self.client.post(reverse("settings"), data)
        self.assertEqual(StoreSettings.load().store_name, "New Name")