from django.test import TestCase
from django.urls import reverse

from .models import User


class LandingTests(TestCase):
    def test_visitors_see_the_landing_page_with_its_sections(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        for needle in ('id="features"', 'id="built-for"', 'id="contact"'):
            self.assertContains(page, needle)
        self.assertContains(page, reverse("login"))

    def test_landing_page_has_no_app_menu(self):
        page = self.client.get("/")
        self.assertNotContains(page, "Voids and Refunds")
        self.assertNotContains(page, "Audit Log")

    def test_signed_in_people_skip_the_landing_page(self):
        boss = User.objects.create_user("boss", password="x12345678", role="admin")
        self.client.force_login(boss)
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))

    def test_cashiers_end_up_on_checkout(self):
        clerk = User.objects.create_user("clerk", password="x12345678", role="cashier")
        self.client.force_login(clerk)
        self.assertRedirects(
            self.client.get("/"), reverse("dashboard"), target_status_code=302
        )

    def test_dashboard_still_needs_a_sign_in(self):
        self.assertRedirects(
            self.client.get(reverse("dashboard")), "/login/?next=/dashboard/"
        )


class PasswordToggleTests(TestCase):
    def test_sign_in_page_has_a_show_password_button(self):
        page = self.client.get(reverse("login"))
        self.assertContains(page, 'id="pw-toggle"')
        self.assertContains(page, 'type="password"')