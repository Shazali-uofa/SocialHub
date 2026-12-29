import json
import uuid
from unittest.mock import patch, MagicMock
from rest_framework.test import APIClient
from .models import Like

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .forms import EntryForm, AuthorProfileForm
from . import follow_logic as fl
from .identity import author_serial
from .models import Entry, AuthorProfile
from .github_sync import sync_github_activity, extract_github_username

# Fake author FQIDs, A and B are on one node, C is on another.
A = "http://node1/api/authors/aaa"
B = "http://node1/api/authors/bbb"
C = "http://node2/api/authors/ccc"

User = get_user_model()


class FollowLogicTests(TestCase):
    def test_request_creates_pending(self):
        # A new request starts as "requesting" and doesn't count as following yet.
        follow, created = fl.request_follow(A, B)
        self.assertTrue(created)
        self.assertEqual(follow.state, "requesting")
        self.assertFalse(fl.is_following(A, B))

    def test_request_twice_does_not_duplicate(self):
        # Sending the same request again must not create a second row.
        fl.request_follow(A, B)
        _, created = fl.request_follow(A, B)
        self.assertFalse(created)

    def test_cannot_follow_self(self):
        with self.assertRaises(ValueError):
            fl.request_follow(A, A)

    def test_accept(self):
        # After B accepts, A is following B and appears in B's followers.
        fl.request_follow(A, B)
        self.assertIsNotNone(fl.accept(A, B))
        self.assertTrue(fl.is_following(A, B))
        self.assertEqual(fl.get_followers(B).count(), 1)

    def test_accept_without_request_returns_none(self):
        # No pending request -> None (the API will return 404).
        self.assertIsNone(fl.accept(A, B))

    def test_deny(self):
        # A denied request is not a follow and leaves the pending list.
        fl.request_follow(A, B)
        fl.deny(A, B)
        self.assertFalse(fl.is_following(A, B))
        self.assertEqual(fl.get_follow_requests(B).count(), 0)

    def test_follow_requests_list(self):
        # B sees both pending requests, from a local and a remote author.
        fl.request_follow(A, B)
        fl.request_follow(C, B)
        self.assertEqual(fl.get_follow_requests(B).count(), 2)

    def test_unfollow(self):
        fl.request_follow(A, B)
        fl.accept(A, B)
        self.assertEqual(fl.unfollow(A, B), 1)
        self.assertFalse(fl.is_following(A, B))

    def test_one_way_follow_is_not_friends(self):
        fl.request_follow(A, B)
        fl.accept(A, B)
        self.assertFalse(fl.are_friends(A, B))

    def test_mutual_accepted_follow_is_friends(self):
        # Both directions accepted -> friends, in either order of arguments.
        fl.request_follow(A, B)
        fl.accept(A, B)
        fl.request_follow(B, A)
        fl.accept(B, A)
        self.assertTrue(fl.are_friends(A, B))
        self.assertTrue(fl.are_friends(B, A))
        self.assertEqual([f.actor_fqid for f in fl.get_friends(A)], [B])

    def test_mutual_but_pending_is_not_friends(self):
        # Friends only after both requests are approved.
        fl.request_follow(A, B)
        fl.accept(A, B)
        fl.request_follow(B, A)  # B's request to A is not accepted yet.
        self.assertFalse(fl.are_friends(A, B))

    def test_unfollow_breaks_friendship(self):
        # Unfriending works by unfollowing.
        fl.request_follow(A, B)
        fl.accept(A, B)
        fl.request_follow(B, A)
        fl.accept(B, A)
        fl.unfollow(A, B)
        self.assertFalse(fl.are_friends(A, B))


class EntryModelTests(TestCase):
    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def setUp(self):
        self.author = get_user_model().objects.create_user("alice", password="pw")

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_fqid_is_a_full_url_built_on_first_save(self):
        entry = Entry.objects.create(author=self.author, title="Hi", content="x")
        self.assertEqual(
            entry.fqid,
            f"http://localhost:8000/api/authors/{self.author.pk}/entries/{entry.id}",
        )

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_fqid_never_changes_after_it_is_set(self):
        entry = Entry.objects.create(author=self.author, title="Hi", content="x")
        original = entry.fqid
        entry.title = "Edited"
        entry.save()
        entry.refresh_from_db()
        self.assertEqual(entry.fqid, original)


class EntryBrowserTests(TestCase):
    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def setUp(self):
        self.alice = get_user_model().objects.create_user("alice", password="pw")

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def make_entry(self, **kwargs):
        defaults = dict(author=self.alice, title="Hello", content="First post")
        defaults.update(kwargs)
        return Entry.objects.create(**defaults)

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def detail_url(self, entry):
        return reverse("social:detail", args=[self.alice.pk, entry.id])

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_create_page_requires_login(self):
        response = self.client.get(reverse("social:create"))
        self.assertEqual(response.status_code, 302)

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_create_entry_then_land_on_its_page(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("social:create"), {"title": "Hello", "content": "First post"}
        )
        entry = Entry.objects.get()
        self.assertEqual(entry.author, self.alice)
        self.assertRedirects(response, self.detail_url(entry))

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_invalid_form_creates_nothing(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("social:create"), {"title": "", "content": "x"}
        )
        self.assertEqual(response.status_code, 200)  # Form shown again with errors.
        self.assertEqual(Entry.objects.count(), 0)

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_detail_shows_the_entry(self):
        entry = self.make_entry()
        response = self.client.get(self.detail_url(entry))
        self.assertContains(response, "Hello")
        self.assertContains(response, "First post")

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_plain_text_is_escaped_not_rendered(self):
        entry = self.make_entry(content="<b>x</b>")
        response = self.client.get(self.detail_url(entry))
        self.assertContains(response, "&lt;b&gt;x&lt;/b&gt;")

    # AI Generated
    # Gemini generated code
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_detail_is_404_if_the_author_in_the_url_is_wrong(self):
        entry = self.make_entry()
        other = get_user_model().objects.create_user("bob", password="pw")
        response = self.client.get(
            reverse("social:detail", args=[other.pk, entry.id])
        )
        self.assertEqual(response.status_code, 404)

    # AI Generated
    # Gemini generated code 2026-11-15
    # Link to chat: https://gemini.google.com/share/d/1lwDc-TcqxhT7Nn3NhUujgclr6Lsjg5KC?usp=sharing
    def test_deleted_entry_cannot_be_found(self):
        entry = self.make_entry(title="Temporary Post", content="Will be deleted")
        self.client.force_login(self.alice)

        # Delete the entry through the browser delete view
        delete_url = reverse(
            "social:entry_delete",
            args=[author_serial(self.alice), entry.id],
        )
        response = self.client.post(delete_url)
        self.assertRedirects(response, reverse("stream"))

        # Confirm the entry is soft-deleted in the database rather than hard-deleted
        entry.refresh_from_db()
        self.assertEqual(entry.visibility, Entry.Visibility.DELETED)

        # Browser detail page returns 404 for both the author and anonymous users
        self.assertEqual(self.client.get(self.detail_url(entry)).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.detail_url(entry)).status_code, 404)

        # Single-entry REST API endpoint returns 404
        api_detail_url = reverse(
            "social:api_entry_detail",
            kwargs={
                "author_serial_id": author_serial(self.alice),
                "entry_id": entry.id,
            },
        )
        self.assertEqual(self.client.get(api_detail_url).status_code, 404)

        # Excluded from the public stream API and the author's public profile
        stream_response = self.client.get(reverse("social:public-stream"))
        self.assertEqual(stream_response.status_code, 200)
        self.assertEqual(stream_response.json()["items"], [])

        profile_response = self.client.get(
            reverse("social:author_profile", args=[author_serial(self.alice)])
        )
        self.assertNotContains(profile_response, "Temporary Post")



class EntryApiTests(APITestCase):
    # AI Assistance
    # Gemini generated test 2026-10-25
    # Link to chat: https://gemini.google.com/share/d/1iSdda54XpuJioB7qLYRiTPP2Wr_ys8jc?usp=sharing
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="pw")
        self.bob = User.objects.create_user(username="bob", password="pw")

        # URL targeting Alice's entry list.
        self.alice_list_url = reverse(
            "social:api_entry_list",
            kwargs={"author_serial_id": author_serial(self.alice)},
        )

    # AI Assistance
    # Gemini generated test 2026-10-25
    # Link to chat: https://gemini.google.com/share/d/1iSdda54XpuJioB7qLYRiTPP2Wr_ys8jc?usp=sharing
    def test_unauthenticated_post_returns_401_or_403(self):
        """Unauthenticated POST to create an entry must fail and not modify DB."""
        payload = {
            "title": "Unauthorized Entry",
            "content": "Should not be created",
            "contentType": "text/plain",
        }

        # Issue POST request without logging in or attaching credentials.
        response = self.client.post(self.alice_list_url, payload, format="json")

        # DRF returns 401 Unauthorized (or 403 Forbidden depending on auth config).
        self.assertIn(
            response.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

        # Verify no database record was created.
        self.assertEqual(Entry.objects.count(), 0)

    # AI Assistance
    # Gemini suggested test 2026-10-25
    # Link to chat: https://gemini.google.com/share/d/1iSdda54XpuJioB7qLYRiTPP2Wr_ys8jc?usp=sharing
    def test_invalid_entry(self):
        self.client.force_authenticate(self.alice)
        payload = {
            "title": "",
            "content": " ",
            "contentType": "text/plain",
        }
        response = self.client.post(self.alice_list_url, payload, format="json")

        self.assertIn(response.status_code, [status.HTTP_400_BAD_REQUEST])

    # AI Assistance
    # Gemini suggested and bug-fixed test 2026-10-25
    # Link to chat: https://gemini.google.com/share/d/1iSdda54XpuJioB7qLYRiTPP2Wr_ys8jc?usp=sharing
    def test_invalid_author(self):
        self.client.force_authenticate(user=self.bob)
        payload = {
            "title": "Cross-Author POst",
            "content": "Inserting into alice's feed",
            "contentType": "text/plain",
        }
        response = self.client.post(self.alice_list_url, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Entry.objects.count(), 0)

    # AI Assistance
    # Gemini suggested test 2026-10-25
    # Link to chat: https://gemini.google.com/share/d/1iSdda54XpuJioB7qLYRiTPP2Wr_ys8jc?usp=sharing
    def test_nonexistent_author_returns_404(self):
        """GET request using a non-existent author serial must return 404."""
        non_existent_url = reverse(
            "social:api_entry_list",
            kwargs={"author_serial_id": "99999"},
        )

        response = self.client.get(non_existent_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("detail", response.data)


class AuthorProfileModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="charlie", password="pw")

    def test_profile_auto_created_with_user(self):
        self.assertTrue(hasattr(self.user, "profile"))
        self.assertIsInstance(self.user.profile.id, uuid.UUID)

    def test_display_name_fallback_to_username(self):
        self.user.profile.display_name = ""
        self.user.profile.save()
        self.assertEqual(self.user.profile.get_display_name(), "charlie")

    def test_custom_display_name(self):
        self.user.profile.display_name = "Charlie Brown"
        self.user.profile.save()
        self.assertEqual(self.user.profile.get_display_name(), "Charlie Brown")


class AuthorProfileBrowserTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="pw")
        self.bob = User.objects.create_user(username="bob", password="pw")

    def test_public_profile_view_accessible_unauthenticated(self):
        url = reverse("social:author_profile", args=[author_serial(self.alice)])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "alice")

    def test_public_profile_shows_public_entries_newest_first(self):
        now = timezone.now()
        e1 = Entry.objects.create(author=self.alice, title="Old Post", content="c1", published=now - timezone.timedelta(days=1))
        e2 = Entry.objects.create(author=self.alice, title="New Post", content="c2", published=now)
        e3 = Entry.objects.create(author=self.alice, title="Secret Post", content="c3", visibility=Entry.Visibility.FRIENDS)
        e4 = Entry.objects.create(author=self.alice, title="Deleted Post", content="c4", visibility=Entry.Visibility.DELETED)

        url = reverse("social:author_profile", args=[author_serial(self.alice)])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "New Post")
        self.assertContains(response, "Old Post")
        self.assertNotContains(response, "Secret Post")
        self.assertNotContains(response, "Deleted Post")

        # "New Post" should be rendered before "Old Post"
        content = response.content.decode("utf-8")
        self.assertTrue(content.index("New Post") < content.index("Old Post"))

    def test_profile_edit_requires_login(self):
        url = reverse("social:author_profile_edit", args=[author_serial(self.alice)])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

    def test_profile_edit_forbidden_for_other_user(self):
        self.client.force_login(self.bob)
        url = reverse("social:author_profile_edit", args=[author_serial(self.alice)])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

    def test_profile_edit_by_owner_updates_profile(self):
        self.client.force_login(self.alice)
        url = reverse("social:author_profile_edit", args=[author_serial(self.alice)])
        response = self.client.post(
            url,
            {
                "display_name": "Alice In Wonderland",
                "description": "Adventurer and tea lover",
                "profile_image": "https://example.com/alice.png",
                "github": "https://github.com/alice",
            },
        )
        self.assertRedirects(response, reverse("social:author_profile", args=[author_serial(self.alice)]))
        self.alice.profile.refresh_from_db()
        self.assertEqual(self.alice.profile.display_name, "Alice In Wonderland")
        self.assertEqual(self.alice.profile.description, "Adventurer and tea lover")
        self.assertEqual(self.alice.profile.profile_image, "https://example.com/alice.png")
        self.assertEqual(self.alice.profile.github, "https://github.com/alice")

    def test_admin_add_user_no_integrity_error(self):
        admin_user = User.objects.create_superuser(username="adminuser", password="adminpass123", email="admin@example.com")
        self.client.force_login(admin_user)
        add_url = reverse("admin:auth_user_add")
        response = self.client.post(
            add_url,
            {
                "username": "newauthor",
                "password1": "SecurePass1234!",
                "password2": "SecurePass1234!",
            },
        )
        self.assertEqual(response.status_code, 302)
        new_author = User.objects.get(username="newauthor")
        self.assertTrue(hasattr(new_author, "profile"))
        self.assertEqual(new_author.profile.get_display_name(), "newauthor")


class AuthorDetailApiTests(APITestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="pw")
        self.alice.profile.display_name = "Alice Wonder"
        self.alice.profile.github = "https://github.com/alicew"
        self.alice.profile.profile_image = "https://example.com/alice.png"
        self.alice.profile.save()

    def test_get_author_detail_success(self):
        url = reverse("social:api_author_detail", kwargs={"author_serial_id": author_serial(self.alice)})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["type"], "author")
        self.assertEqual(response.data["displayName"], "Alice Wonder")
        self.assertEqual(response.data["github"], "https://github.com/alicew")
        self.assertEqual(response.data["profileImage"], "https://example.com/alice.png")
        self.assertEqual(response.data["web"], f"http://localhost:8000/authors/{author_serial(self.alice)}")
        self.assertIn(f"/api/authors/{author_serial(self.alice)}", response.data["id"])

    def test_get_nonexistent_author_detail_404(self):
        url = reverse("social:api_author_detail", kwargs={"author_serial_id": "99999"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_entry_list_conforms_to_spec(self):
        Entry.objects.create(author=self.alice, title="Test Entry", content="content")
        url = reverse("social:api_entry_list", kwargs={"author_serial_id": author_serial(self.alice)})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["type"], "entries")
        self.assertEqual(response.data["page_number"], 1)
        self.assertEqual(response.data["size"], 10)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["src"]), 1)
        item = response.data["src"][0]
        self.assertEqual(item["type"], "entry")
        self.assertIn("web", item)
        self.assertIn("id", item)


class GitHubSyncTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="dev", password="pw")
        self.author.profile.github = "https://github.com/octocat"
        self.author.profile.save()

    def test_extract_username(self):
        self.assertEqual(extract_github_username("https://github.com/octocat"), "octocat")
        self.assertEqual(extract_github_username("https://github.com/octocat/"), "octocat")
        self.assertEqual(extract_github_username("octocat"), "octocat")
        self.assertEqual(extract_github_username(""), "")

    @patch("urllib.request.urlopen")
    def test_sync_github_activity_creates_public_entry_and_prevents_duplicate(self, mock_urlopen):
        fake_events = [
            {
                "id": "123456",
                "type": "PushEvent",
                "repo": {"name": "octocat/Hello-World"},
                "created_at": "2026-10-25T12:00:00Z",
                "payload": {
                    "commits": [{"message": "Fix bug in main"}]
                },
            }
        ]
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.read.return_value = json.dumps(fake_events).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_response

        # First sync: creates 1 entry
        created = sync_github_activity(self.author)
        self.assertEqual(created, 1)
        self.assertEqual(Entry.objects.filter(author=self.author).count(), 1)
        entry = Entry.objects.get(author=self.author)
        self.assertEqual(entry.github_event_id, "123456")
        self.assertEqual(entry.visibility, Entry.Visibility.PUBLIC)
        self.assertIn("Fix bug in main", entry.content)

        # Second sync: event is already saved, duplicate should be prevented
        created_again = sync_github_activity(self.author)
        self.assertEqual(created_again, 0)
        self.assertEqual(Entry.objects.filter(author=self.author).count(), 1)


class LikeApiTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            username="like_alice",
            password="password123",
        )
        self.bob = User.objects.create_user(
            username="like_bob",
            password="password123",
        )

        self.entry = Entry.objects.create(
            author=self.alice,
            title="Test Entry",
            content="Test content",
            visibility=Entry.Visibility.PUBLIC,
        )

        self.url = reverse(
            "social:api_entry_likes",
            kwargs={
                "author_serial_id": author_serial(self.alice),
                "entry_id": self.entry.id,
            },
        )

        self.client = APIClient()

    def test_like_entry(self):
        self.client.force_authenticate(user=self.bob)
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Like.objects.count(), 1)

    def test_double_like_is_not_duplicated(self):
        self.client.force_authenticate(user=self.bob)

        self.client.post(self.url)
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Like.objects.count(), 1)

    def test_anonymous_cannot_like(self):
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(Like.objects.count(), 0)
