import time
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .models import AuditLog, User


class LoginLockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User.objects.create_user("clerk", password="right-pass-123", role="cashier")

    def setUp(self):
        cache.clear()

    def wrong(self):
        return self.client.post(
            reverse("login"), {"username": "clerk", "password": "nope"}
        )

    def right(self):
        return self.client.post(
            reverse("login"), {"username": "clerk", "password": "right-pass-123"}
        )

    def test_four_wrong_tries_do_not_lock(self):
        for _ in range(4):
            response = self.wrong()
            self.assertNotContains(response, 'id="lock-box"')

    def test_fifth_wrong_try_shows_the_timer(self):
        for _ in range(4):
            self.wrong()
        self.assertContains(self.wrong(), 'id="lock-box"')

    def test_correct_password_is_refused_while_locked(self):
        for _ in range(5):
            self.wrong()
        response = self.right()
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_refreshing_the_page_keeps_the_timer(self):
        for _ in range(5):
            self.wrong()
        self.assertContains(self.client.get(reverse("login")), 'id="lock-box"')

    def test_lock_ends_after_ten_seconds(self):
        for _ in range(5):
            self.wrong()
        with patch("core.views.now_ts", return_value=time.time() + 11):
            response = self.right()
        self.assertEqual(response.status_code, 302)

    def test_a_good_sign_in_resets_the_count(self):
        for _ in range(3):
            self.wrong()
        self.assertEqual(self.right().status_code, 302)
        self.client.logout()
        for _ in range(4):
            self.assertNotContains(self.wrong(), 'id="lock-box"')

    def test_the_lock_is_written_to_the_audit_log(self):
        for _ in range(5):
            self.wrong()
        self.assertTrue(AuditLog.objects.filter(action="login_locked").exists())