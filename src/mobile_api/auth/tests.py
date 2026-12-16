import unittest

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase


User = get_user_model()


@unittest.skipUnless(settings.MOBILE_API_ENABLED, "Mobil API o'chirilgan (MOBILE_API_ENABLED=False)")
class MobileAuthAPITests(APITestCase):
    def setUp(self):
        self.username = "testuser"
        self.password = "testpass123"
        self.user = User.objects.create_user(username=self.username, password=self.password)

    def _login(self):
        res = self.client.post(
            "/api/mobile/auth/login/",
            {"username": self.username, "password": self.password},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertIn("refresh", res.data)
        return res.data["access"], res.data["refresh"]

    def test_login_success_returns_tokens_and_user(self):
        res = self.client.post(
            "/api/mobile/auth/login/",
            {"username": self.username, "password": self.password},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertIn("refresh", res.data)
        self.assertIn("user", res.data)
        self.assertEqual(res.data["user"]["username"], self.username)
        self.assertIn("theme", res.data["user"])
        self.assertIn("has_app_password", res.data["user"])

    def test_login_invalid_password_returns_error(self):
        res = self.client.post(
            "/api/mobile/auth/login/",
            {"username": self.username, "password": "wrong"},
            format="json",
        )
        self.assertEqual(res.status_code, 401)

    def test_refresh_works(self):
        _, refresh = self._login()
        res = self.client.post("/api/mobile/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)

    def test_me_requires_auth_and_works_with_token(self):
        res = self.client.get("/api/mobile/auth/me/")
        self.assertEqual(res.status_code, 401)

        access, _ = self._login()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        res = self.client.get("/api/mobile/auth/me/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["username"], self.username)

    def test_patch_me_updates_theme(self):
        access, _ = self._login()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        res = self.client.patch("/api/mobile/auth/me/", {"theme": "dark"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["theme"], "dark")

        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, "dark")

    def test_app_password_set_verify_and_reset(self):
        access, _ = self._login()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        res = self.client.post("/api/mobile/auth/app-password/", {"password_2": "1111"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["has_app_password"])
        self.assertNotIn("password_2", res.data)

        verify = self.client.post("/api/mobile/auth/app-password/verify/", {"password_2": "1111"}, format="json")
        self.assertEqual(verify.status_code, 200)
        self.assertTrue(verify.data["valid"])
        self.assertTrue(verify.data["has_app_password"])

        bad_reset = self.client.post(
            "/api/mobile/auth/app-password/reset/",
            {"password": "wrong", "new_password_2": "2222"},
            format="json",
        )
        self.assertEqual(bad_reset.status_code, 400)

        reset = self.client.post(
            "/api/mobile/auth/app-password/reset/",
            {"password": self.password, "new_password_2": "2222"},
            format="json",
        )
        self.assertEqual(reset.status_code, 200)

        verify2 = self.client.post("/api/mobile/auth/app-password/verify/", {"password_2": "2222"}, format="json")
        self.assertEqual(verify2.status_code, 200)
        self.assertTrue(verify2.data["valid"])
