"""Integration tests for account creation and login."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AccountTests(TestCase):
    def test_registration_form_page(self):
        response = self.client.get(reverse("register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create your account")

    def test_registration_requires_admin_approval(self):
        # Register a new user
        response = self.client.post(reverse("register"), {
            "username": "testapproval",
            "email": "test@example.com",
            "password1": "TestPassword123!",
            "password2": "TestPassword123!",
        })

        user = get_user_model().objects.get(username="testapproval")

        # Registration succeeds but account is inactive
        self.assertEqual(response.status_code, 200)
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password("TestPassword123!"))

        # User is not automatically logged in
        self.assertNotIn("_auth_user_id", self.client.session)

        # Login must fail before admin approval
        self.assertFalse(self.client.login(
            username="testapproval",
            password="TestPassword123!",
        ))

        # Simulate an admin approving the account
        user.is_active = True
        user.save(update_fields=["is_active"])

        # Login succeeds after approval
        self.assertTrue(self.client.login(
            username="testapproval",
            password="TestPassword123!",
        ))
    def test_duplicate_email_does_not_save_account(self):
        get_user_model().objects.create_user(username="first", email="name@example.com", password="firstPwd!473")
        response = self.client.post(reverse("register"), {
            "username": "second", "email": "NAME@example.com",
            "password1": "VerySecurePass_473!", "password2": "VerySecurePass_473!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "email already exists")
        self.assertFalse(get_user_model().objects.filter(username="second").exists())

    def test_password_mismatch_does_not_save_account(self):
        response = self.client.post(reverse("register"), {
            "username": "mismatch", "email": "mismatch@example.com",
            "password1": "VerySecurePass_473!", "password2": "DifferentPassword_473!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="mismatch").exists())

    def test_login_and_post_only_logout(self):
        get_user_model().objects.create_user(username="member", password="VerySecurePass_473!")
        response = self.client.post(reverse("login"), {"username": "member", "password": "VerySecurePass_473!"})
        self.assertRedirects(response, reverse("stream"))
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_custom_login_and_logout_urls_are_used(self):
        # Built-in auth URLs use the same route names. Our custom pages
        # should win whenever templates call {% url 'login' %}.
        self.assertEqual(reverse("login"), "/login/")
        self.assertEqual(reverse("logout"), "/logout/")

    def test_feed_shows_guest_login_and_register_links(self):
        response = self.client.get(reverse("stream"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, 'href="/login/"')
        self.assertContains(response, 'href="/register/"')
        self.assertNotContains(response, 'action="/logout/"')

    def test_feed_shows_post_logout_form_when_signed_in(self):
        get_user_model().objects.create_user(
            username="signed_in_member", password="VerySecurePass_473!"
        )
        self.client.login(username="signed_in_member", password="VerySecurePass_473!")
        response = self.client.get(reverse("stream"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, 'action="/logout/"')
        self.assertContains(response, 'method="post"')
        self.assertNotContains(response, 'href="/login/"')

    def test_nav_links_for_guests(self):
        # The standalone login form has a registration link, not a self-link.
        response = self.client.get(reverse("login"))
        self.assertContains(response, reverse("register"))
        self.assertContains(response, "Welcome Back")
