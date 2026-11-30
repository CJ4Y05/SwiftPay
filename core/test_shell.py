from django.test import TestCase
from django.urls import reverse

from .models import User


class ShellTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = User.objects.create_user("boss", password="x12345678", role="admin")

    def test_sign_in_page_has_the_logging_in_popup(self):
        page = self.client.get(reverse("login"))
        self.assertContains(page, 'id="login-dialog"')
        self.assertContains(page, "Logging in")

    def test_signing_out_asks_first(self):
        self.client.force_login(self.boss)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, 'id="signout-dialog"')
        self.assertContains(page, 'id="signout-btn"')

    def test_search_and_alert_buttons_are_gone(self):
        self.client.force_login(self.boss)
        page = self.client.get(reverse("dashboard"))
        self.assertNotContains(page, 'aria-label="Search"')
        self.assertNotContains(page, 'aria-label="Alerts"')

    def test_offline_mode_card_is_gone(self):
        self.client.force_login(self.boss)
        page = self.client.get(reverse("dashboard"))
        self.assertNotContains(page, "Offline Mode")