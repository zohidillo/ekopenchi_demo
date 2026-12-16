"""VPS deploy: django-axes brute-force lockout on the web login."""
from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from axes.models import AccessAttempt
from src.apps.core.views.auth.lockout import LOCKOUT_MESSAGE
from src.apps.tests.base import shown_text
from src.core.client_ip import client_ip

LOGIN_URL = "/"


@override_settings(AXES_ENABLED=True, AXES_VERBOSE=False, AXES_FAILURE_LIMIT=5, CLIENT_IP_PROXY_COUNT=1)
class AxesLockoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="kassir", password="togri-parol-1")

    def attempt(self, password, ip="203.0.113.7"):
        return self.client.post(LOGIN_URL, {"username": "kassir", "password": password},
                                HTTP_X_FORWARDED_FOR=ip, REMOTE_ADDR="172.18.0.5")

    def fail(self, times, ip="203.0.113.7"):
        return [self.attempt("xato-parol", ip) for _ in range(times)]

    def test_login_locked_after_five_failures(self):
        responses = self.fail(4)
        self.assertTrue(all(r.status_code == 200 for r in responses))
        self.assertEqual(self.fail(1)[0].status_code, 429)
        # the right password does not help while the lock lasts
        response = self.attempt("togri-parol-1")
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_message_is_uzbek(self):
        self.fail(4)
        response = self.fail(1)[0]
        text = shown_text(response)
        self.assertIn(LOCKOUT_MESSAGE, text)
        self.assertNotIn("Login yoki parol noto'g'ri |", text)  # only the lockout toast, not the generic one
        self.assertTemplateUsed(response, "auth/login.html")

    def test_successful_login_resets_counter(self):
        self.fail(4)
        response = self.attempt("togri-parol-1")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(AccessAttempt.objects.filter(username="kassir").exists())
        self.client.logout()
        self.assertTrue(all(r.status_code == 200 for r in self.fail(4)))

    def test_ip_taken_from_x_forwarded_for(self):
        self.fail(5, ip="203.0.113.7")
        self.assertEqual(list(AccessAttempt.objects.values_list("ip_address", flat=True)), ["203.0.113.7"])
        # the same username from another client IP is not locked
        self.assertEqual(self.attempt("togri-parol-1", ip="198.51.100.9").status_code, 302)


class ClientIpTests(SimpleTestCase):
    def request(self, xff):
        return RequestFactory().get("/", HTTP_X_FORWARDED_FOR=xff, REMOTE_ADDR="172.18.0.5")

    @override_settings(CLIENT_IP_PROXY_COUNT=1)
    def test_right_most_entry_is_used_behind_one_proxy(self):
        self.assertEqual(client_ip(self.request("203.0.113.7")), "203.0.113.7")
        self.assertEqual(client_ip(self.request("1.2.3.4, 203.0.113.7")), "203.0.113.7")  # forged left part
        self.assertEqual(client_ip(self.request("not-an-ip")), "172.18.0.5")

    @override_settings(CLIENT_IP_PROXY_COUNT=0)
    def test_header_ignored_without_proxy(self):
        self.assertEqual(client_ip(self.request("203.0.113.7")), "172.18.0.5")
