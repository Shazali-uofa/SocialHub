
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .follow_logic import get_followers, get_following
from .models import Follow, AuthorProfile
from .viewer_context import user_fqid


User = get_user_model()


class ProfileTests(TestCase):

    def setUp(self):
        # Create three test users
        self.john = User.objects.create_user(
            username="john",
            password="TestPassword123!"
        )

        self.alex = User.objects.create_user(
            username="alex",
            password="TestPassword123!"
        )

        self.sam = User.objects.create_user(
            username="sam",
            password="TestPassword123!"
        )

        self.profile_url = reverse("social:profile")

    def create_follow(self, follower, target, state=Follow.ACCEPTED):
        # Create a follow relationship between two users
        return Follow.objects.create(
            actor_fqid=user_fqid(follower),
            object_fqid=user_fqid(target),
            state=state
        )

    def test_profile_requires_login(self):
        # Guests should be redirected to login
        response = self.client.get(self.profile_url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_profile_displays_username(self):
        # The logged-in user's name should appear
        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "social/profile.html")
        self.assertContains(response, "john")

    def test_profile_has_followers_and_following_buttons(self):
        # Both buttons should appear on the profile
        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertContains(response, 'id="followers-button"')
        self.assertContains(response, 'id="following-button"')

    def test_profile_starts_with_zero_counts(self):
        # A new user should have no followers or following
        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertEqual(response.context["follower_count"], 0)
        self.assertEqual(response.context["following_count"], 0)

    def test_profile_counts_followers(self):
        # Alex and Sam follow John
        self.create_follow(self.alex, self.john)
        self.create_follow(self.sam, self.john)

        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertEqual(response.context["follower_count"], 2)
        self.assertEqual(response.context["following_count"], 0)

        self.assertContains(response, "alex")
        self.assertContains(response, "sam")

    def test_profile_counts_following(self):
        # John follows Alex and Sam
        self.create_follow(self.john, self.alex)
        self.create_follow(self.john, self.sam)

        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertEqual(response.context["follower_count"], 0)
        self.assertEqual(response.context["following_count"], 2)

        self.assertContains(response, "alex")
        self.assertContains(response, "sam")

    def test_pending_follow_does_not_count(self):
        # Pending requests must not count as followers
        self.create_follow(
            self.alex,
            self.john,
            state=Follow.REQUESTING
        )

        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertEqual(response.context["follower_count"], 0)
        self.assertEqual(response.context["following_count"], 0)

    def test_followers_and_following_are_separate(self):
        # Alex follows John, while John follows Sam
        self.create_follow(self.alex, self.john)
        self.create_follow(self.john, self.sam)

        self.client.force_login(self.john)

        response = self.client.get(self.profile_url)

        self.assertEqual(response.context["follower_count"], 1)
        self.assertEqual(response.context["following_count"], 1)

        followers = response.context["followers"]
        following = response.context["following"]

        self.assertEqual(followers[0]["name"], "alex")
        self.assertEqual(following[0]["name"], "sam")

# AI Assistance for whole class
# Gemini generated tests 2026-11-15
# Link to chat: https://gemini.google.com/share/d/19vb1nZzkJBPk5-UhnT6WgcE3-rY0nHuw?usp=sharing
class ProfileEditTests(TestCase):

    def setUp(self):
        self.john = User.objects.create_user(
            username="john",
            password="TestPassword123!"
        )
        self.alex = User.objects.create_user(
            username="alex",
            password="TestPassword123!"
        )

        # Ensure John has an AuthorProfile instance
        self.john_profile, _ = AuthorProfile.objects.get_or_create(user=self.john)

        self.profile_url = reverse("social:profile")
        self.author_profile_url = reverse(
            "social:author_profile",
            kwargs={"author_serial": self.john.pk}
        )
        self.edit_url = reverse(
            "social:author_profile_edit",
            kwargs={"author_serial": self.john.pk}
        )

    def test_edit_profile_requires_login(self):
        # Guests should be redirected to login
        response = self.client.get(self.edit_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_other_user_cannot_edit_profile(self):
        # Alex should not be able to access or submit John's edit page
        self.client.force_login(self.alex)

        get_response = self.client.get(self.edit_url)
        self.assertIn(get_response.status_code, (302, 403))

        post_response = self.client.post(
            self.edit_url,
            {"display_name": "Hacked Name"}
        )
        self.assertIn(post_response.status_code, (302, 403))

        self.john_profile.refresh_from_db()
        self.assertNotEqual(self.john_profile.display_name, "Hacked Name")

    def test_owner_can_load_edit_profile_page(self):
        self.client.force_login(self.john)

        response = self.client.get(self.edit_url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "social/profile_edit.html")

    def test_edit_display_name(self):
        self.client.force_login(self.john)

        response = self.client.post(
            self.edit_url,
            {
                "display_name": "John Doe",
                "description": "",
                "github": "",
                "profile_image": "",
            },
        )

        self.assertRedirects(response, self.author_profile_url)
        self.john_profile.refresh_from_db()
        self.assertEqual(self.john_profile.display_name, "John Doe")

        # Verify updated name appears on both profile views
        author_page = self.client.get(self.author_profile_url)
        self.assertContains(author_page, "John Doe")

        my_profile_page = self.client.get(self.profile_url)
        self.assertContains(my_profile_page, "John Doe")

    def test_edit_description(self):
        self.client.force_login(self.john)
        bio_text = "Building distributed social networks in Django."

        response = self.client.post(
            self.edit_url,
            {
                "display_name": "john",
                "description": bio_text,
                "github": "",
                "profile_image": "",
            },
        )

        self.assertRedirects(response, self.author_profile_url)
        self.john_profile.refresh_from_db()
        self.assertEqual(self.john_profile.description, bio_text)

        author_page = self.client.get(self.author_profile_url)
        self.assertContains(author_page, bio_text)

    def test_edit_github_url(self):
        self.client.force_login(self.john)
        github_url = "https://github.com/johndoe"

        response = self.client.post(
            self.edit_url,
            {
                "display_name": "john",
                "description": "",
                "github": github_url,
                "profile_image": "",
            },
        )

        self.assertRedirects(response, self.author_profile_url)
        self.john_profile.refresh_from_db()
        self.assertEqual(self.john_profile.github, github_url)

        author_page = self.client.get(self.author_profile_url)
        self.assertContains(author_page, f'href="{github_url}"')

    def test_edit_invalid_github_url_shows_error(self):
        self.client.force_login(self.john)

        response = self.client.post(
            self.edit_url,
            {
                "display_name": "john",
                "description": "",
                "github": "not-a-valid-url",
                "profile_image": "",
            },
        )

        # Form should re-render with validation error instead of redirecting
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "github", "Enter a valid URL.")

        self.john_profile.refresh_from_db()
        self.assertEqual(self.john_profile.github, "")

    def test_edit_profile_image_and_fallback(self):
        self.client.force_login(self.john)
        image_url = "https://example.com/avatars/john.png"

        # 1. Set a profile image URL
        response = self.client.post(
            self.edit_url,
            {
                "display_name": "john",
                "description": "",
                "github": "",
                "profile_image": image_url,
            },
        )

        self.assertRedirects(response, self.author_profile_url)
        self.john_profile.refresh_from_db()
        self.assertEqual(self.john_profile.profile_image, image_url)

        author_page = self.client.get(self.author_profile_url)
        self.assertContains(author_page, f'src="{image_url}"')

        # 2. Clear the profile image to verify fallback initial renders
        self.client.post(
            self.edit_url,
            {
                "display_name": "john",
                "description": "",
                "github": "",
                "profile_image": "",
            },
        )
        cleared_page = self.client.get(self.author_profile_url)
        self.assertNotContains(cleared_page, f'src="{image_url}"')
