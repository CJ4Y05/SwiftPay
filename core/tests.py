from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import AuditLog, Category, Product, StockMovement, User
from .services import create_sale

# What each role gets when it opens each page:
# 200 = allowed, 403 = refused, 302 = sent somewhere else
EXPECTED = {
    "admin": {
        "dashboard": 200, "checkout": 200, "product_list": 200, "inventory": 200,
        "stock_in": 200, "transactions": 200, "voids": 200, "audit_log": 200,
        "settings": 200, "users_list": 200,
    },
    "manager": {
        "dashboard": 200, "checkout": 200, "product_list": 200, "inventory": 200,
        "stock_in": 200, "transactions": 200, "voids": 200, "audit_log": 403,
        "settings": 200, "users_list": 403,
    },
    "cashier": {
        "dashboard": 302, "checkout": 200, "product_list": 403, "inventory": 200,
        "stock_in": 403, "transactions": 200, "voids": 200, "audit_log": 403,
        "settings": 200, "users_list": 403,
    },
    "auditor": {
        "dashboard": 200, "checkout": 403, "product_list": 200, "inventory": 200,
        "stock_in": 403, "transactions": 200, "voids": 200, "audit_log": 200,
        "settings": 200, "users_list": 403,
    },
}


class RoleAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for role in EXPECTED:
            User.objects.create_user(username=role, password="pass12345", role=role)

    def sign_in(self, username):
        self.client.force_login(User.objects.get(username=username))

    def test_access_table(self):
        for role, pages in EXPECTED.items():
            self.sign_in(role)
            for name, expected in pages.items():
                response = self.client.get(reverse(name))
                with self.subTest(role=role, page=name):
                    self.assertEqual(response.status_code, expected)

    def test_sidebar_matches_role(self):
        self.sign_in("cashier")
        page = self.client.get(reverse("checkout"))
        self.assertContains(page, "Checkout")
        self.assertNotContains(page, "Audit Log")
        self.assertNotContains(page, "Users and Roles")

        self.sign_in("admin")
        page = self.client.get(reverse("checkout"))
        self.assertContains(page, "Audit Log")
        self.assertContains(page, "Users and Roles")

    def test_cashier_cannot_open_someone_elses_receipt(self):
        category = Category.objects.create(name="Test")
        product = Product.objects.create(
            sku="T-1", name="Thing", category=category, price=Decimal("50.00")
        )
        boss = User.objects.get(username="admin")
        cashier = User.objects.get(username="cashier")
        StockMovement.objects.create(product=product, quantity=10, reason="restock", user=boss)

        cart = [{"product_id": product.id, "quantity": 1}]
        pay = [{"method": "cash", "amount": "50"}]
        mine, _ = create_sale(cashier, cart, pay)
        theirs, _ = create_sale(boss, cart, pay)

        self.sign_in("cashier")
        page = self.client.get(reverse("transactions"), {"sale": theirs.pk})
        self.assertContains(page, mine.receipt_no)
        self.assertNotContains(page, theirs.receipt_no)


class UserManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = User.objects.create_user("boss", password="pass12345", role="admin")
        cls.clerk = User.objects.create_user("clerk", password="pass12345", role="cashier")

    def setUp(self):
        self.client.force_login(self.boss)

    def edit(self, user, **fields):
        data = {"first_name": "", "last_name": "", "role": user.role}
        data.update(fields)
        return self.client.post(reverse("user_edit", args=[user.pk]), data)

    def test_new_user_can_sign_in(self):
        response = self.client.post(reverse("user_add"), {
            "username": "newbie", "first_name": "", "last_name": "", "role": "cashier",
            "password1": "Sturdy-pass-2026", "password2": "Sturdy-pass-2026",
        })
        self.assertRedirects(response, reverse("users_list"))
        self.assertTrue(self.client.login(username="newbie", password="Sturdy-pass-2026"))

    def test_weak_password_is_refused(self):
        self.client.post(reverse("user_add"), {
            "username": "weak", "first_name": "", "last_name": "", "role": "cashier",
            "password1": "password123", "password2": "password123",
        })
        self.assertFalse(User.objects.filter(username="weak").exists())

    def test_admin_cannot_demote_or_deactivate_self(self):
        # No is_active in the data means "unticked"; the server must ignore it for yourself
        self.edit(self.boss, role="cashier")
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.role, "admin")
        self.assertTrue(self.boss.is_active)

    def test_role_change_clears_pin_and_is_audited(self):
        manager = User.objects.create_user("mgr", password="pass12345", role="manager")
        manager.pin_hash = "not-a-real-hash"
        manager.save()
        self.edit(manager, role="cashier", is_active="on")
        manager.refresh_from_db()
        self.assertEqual(manager.role, "cashier")
        self.assertEqual(manager.pin_hash, "")
        self.assertTrue(
            AuditLog.objects.filter(action="user_role_changed", reference="mgr").exists()
        )

    def test_deactivated_user_cannot_sign_in(self):
        self.edit(self.clerk, role="cashier")  # is_active left out, so unticked
        self.client.logout()
        self.assertFalse(self.client.login(username="clerk", password="pass12345"))
        self.assertTrue(
            AuditLog.objects.filter(action="user_deactivated", reference="clerk").exists()
        )

    def test_password_reset_works_and_is_audited(self):
        self.client.post(reverse("user_password", args=[self.clerk.pk]), {
            "new_password1": "Another-sturdy-2026", "new_password2": "Another-sturdy-2026",
        })
        self.client.logout()
        self.assertFalse(self.client.login(username="clerk", password="pass12345"))
        self.assertTrue(self.client.login(username="clerk", password="Another-sturdy-2026"))
        self.assertTrue(
            AuditLog.objects.filter(action="password_reset", reference="clerk").exists()
        )