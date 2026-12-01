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

class PrivacyAndCreditTests(TestCase):
    def test_privacy_page_is_public_and_linked_from_landing(self):
        self.assertContains(self.client.get(reverse("privacy")), "Privacy Policy")
        self.assertContains(self.client.get("/"), reverse("privacy"))

    def test_landing_credits_cf_solutions(self):
        page = self.client.get("/")
        self.assertContains(page, 'id="cf-solutions"')
        self.assertContains(page, "CF Solutions")

    def test_landing_shows_a_system_preview(self):
        page = self.client.get("/")
        self.assertContains(page, 'id="overview"')
        self.assertContains(page, "img/checkout-preview.png")


class ConsultationTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def valid(self, **extra):
        data = {"full_name": "Ana Cruz", "email": "ana@example.com"}
        data.update(extra)
        return data

    def test_login_and_landing_link_to_booking(self):
        self.assertContains(self.client.get(reverse("login")), reverse("book_consultation"))
        self.assertContains(self.client.get("/"), reverse("book_consultation"))

    def test_booking_saves_the_request(self):
        from .models import ConsultationRequest
        response = self.client.post(reverse("book_consultation"), self.valid(business_name="Ana's Cafe"))
        self.assertRedirects(response, reverse("book_consultation") + "?sent=1")
        req = ConsultationRequest.objects.get()
        self.assertEqual((req.full_name, req.business_name), ("Ana Cruz", "Ana's Cafe"))
        self.assertContains(self.client.get(response.url), "Request received")

    def test_name_and_email_are_required(self):
        from .models import ConsultationRequest
        page = self.client.post(reverse("book_consultation"), {"email": "not-an-email"})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(ConsultationRequest.objects.count(), 0)

    def test_past_dates_are_rejected(self):
        from .models import ConsultationRequest
        self.client.post(reverse("book_consultation"), self.valid(preferred_date="2000-01-01"))
        self.assertEqual(ConsultationRequest.objects.count(), 0)

    def test_too_many_requests_are_refused(self):
        from .models import ConsultationRequest
        from .views import CONSULT_MAX_PER_HOUR
        for _ in range(CONSULT_MAX_PER_HOUR + 2):
            self.client.post(reverse("book_consultation"), self.valid())
        self.assertEqual(ConsultationRequest.objects.count(), CONSULT_MAX_PER_HOUR)
