from django.test import TestCase
from django.urls import reverse

from .models import Category, User


class CategoryAddTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user("mgr", password="x12345678", role="manager")
        cls.cashier = User.objects.create_user("clerk", password="x12345678", role="cashier")
        cls.auditor = User.objects.create_user("aud", password="x12345678", role="auditor")

    def test_manager_can_add_a_category(self):
        self.client.force_login(self.manager)
        self.client.post(reverse("category_add"), {"name": "Snacks"})
        self.assertTrue(Category.objects.filter(name="Snacks").exists())

    def test_duplicate_name_is_refused(self):
        Category.objects.create(name="Snacks")
        self.client.force_login(self.manager)
        self.client.post(reverse("category_add"), {"name": "Snacks"})
        self.assertEqual(Category.objects.filter(name="Snacks").count(), 1)

    def test_cashier_cannot_add_a_category(self):
        self.client.force_login(self.cashier)
        response = self.client.post(reverse("category_add"), {"name": "Sneaky"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Category.objects.filter(name="Sneaky").exists())

    def test_button_only_shows_for_people_who_can_use_it(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("product_list")), 'id="category-open"')
        self.client.force_login(self.auditor)
        self.assertNotContains(self.client.get(reverse("product_list")), 'id="category-open"')