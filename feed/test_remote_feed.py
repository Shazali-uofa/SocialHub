
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import RequestFactory, TestCase
from django.utils import timezone
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from social.models import (
    Entry,
    Follow,
    Node,
    RemoteInboxItem,
)
from .views import stream


User = get_user_model()


class RemoteFeedTests(TestCase):
    """Test local and remote posts in the SocialHub feed."""

    def setUp(self):
        self.factory = RequestFactory()

        # Two local users
        self.user = User.objects.create_user(
            username="henil",
            password="test12345",
        )

        self.other_user = User.objects.create_user(
            username="otheruser",
            password="test12345",
        )

        # Local author URL
        self.local_fqid = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{self.user.pk}"
        )

        # Trusted remote node and author
        self.remote_url = "https://remote.example.com"
        self.remote_author = (
            f"{self.remote_url}/api/authors/5"
        )

        self.node = Node.objects.create(
            url=self.remote_url,
            username="remote_test_node",
            password_hash=make_password("test12345"),
            is_active=True,
        )

    # ------------------------------------------
    # Helper functions
    # ------------------------------------------

    def create_remote_post(
        self,
        title="Remote Test Post",
        content="Hello from Node B!",
        visibility="PUBLIC",
        recipient=None,
        published=None,
        post_id=None,
        author_id=None,
    ):
        recipient = recipient or self.user
        author_id = author_id or self.remote_author

        post_id = post_id or str(uuid4())

        fqid = f"{author_id}/entries/{post_id}"

        published = published or timezone.now()

        payload = {
            "type": "entry",
            "id": fqid,
            "author": {
                "type": "author",
                "id": author_id,
                "displayName": "Andrej",
            },
            "title": title,
            "description": "A post from another node",
            "content": content,
            "contentType": "text/plain",
            "visibility": visibility,
            "published": published.isoformat(),
        }

        return RemoteInboxItem.objects.create(
            recipient=recipient,
            sender_node=self.node,
            object_fqid=fqid,
            author_fqid=author_id,
            object_type="entry",
            payload=payload,
        )

    def create_local_post(self):
        return Entry.objects.create(
            author=self.user,
            title="Local Test Post",
            description="A local post",
            content="Hello from Node A!",
            content_type=Entry.ContentType.PLAIN,
            visibility=Entry.Visibility.PUBLIC,
        )

    def follow_remote(self):
        return Follow.objects.create(
            actor_fqid=self.local_fqid,
            object_fqid=self.remote_author,
            state=Follow.ACCEPTED,
        )

    def remote_follows_back(self):
        return Follow.objects.create(
            actor_fqid=self.remote_author,
            object_fqid=self.local_fqid,
            state=Follow.ACCEPTED,
        )

    def get_feed(self, mode="all", user=None):
        if user is None:
            user = self.user

        request = self.factory.get(
            "/feed/",
            {"filter": mode},
        )

        request.user = user

        response = stream(request)

        self.assertEqual(response.status_code, 200)

        return response.content.decode("utf-8")

    # ------------------------------------------
    # Public remote posts
    # ------------------------------------------

    def test_remote_public_post_appears(self):
        self.create_remote_post(
            title="Hello From Andrej"
        )

        html = self.get_feed()

        self.assertIn("Hello From Andrej", html)

    def test_remote_author_name_appears(self):
        self.create_remote_post()

        html = self.get_feed()

        self.assertIn("Andrej", html)
        self.assertIn("Remote author", html)

    def test_remote_post_content_appears(self):
        self.create_remote_post(
            content="This is my first remote post!"
        )

        html = self.get_feed()

        self.assertIn(
            "This is my first remote post!",
            html,
        )

    # ------------------------------------------
    # Local and remote together
    # ------------------------------------------

    def test_local_and_remote_posts_appear(self):
        self.create_local_post()

        self.create_remote_post()

        html = self.get_feed()

        self.assertIn("Local Test Post", html)
        self.assertIn("Remote Test Post", html)

    # ------------------------------------------
    # Following filter
    # ------------------------------------------

    def test_remote_post_hidden_in_following_without_follow(self):
        self.create_remote_post()

        html = self.get_feed("following")

        self.assertNotIn("Remote Test Post", html)

    def test_remote_post_appears_when_following(self):
        self.follow_remote()

        self.create_remote_post()

        html = self.get_feed("following")

        self.assertIn("Remote Test Post", html)

    # ------------------------------------------
    # Friends-only visibility
    # ------------------------------------------

    def test_friends_post_hidden_without_mutual_follow(self):
        self.follow_remote()

        self.create_remote_post(
            title="Private Friends Post",
            visibility="FRIENDS",
        )

        html = self.get_feed()

        self.assertNotIn(
            "Private Friends Post",
            html,
        )

    def test_friends_post_visible_with_mutual_follow(self):
        self.follow_remote()
        self.remote_follows_back()

        self.create_remote_post(
            title="Private Friends Post",
            visibility="FRIENDS",
        )

        html = self.get_feed()

        self.assertIn(
            "Private Friends Post",
            html,
        )

    # ------------------------------------------
    # Deleted and unlisted posts
    # ------------------------------------------

    def test_deleted_remote_post_hidden(self):
        self.create_remote_post(
            title="Deleted Remote Post",
            visibility="DELETED",
        )

        html = self.get_feed()

        self.assertNotIn(
            "Deleted Remote Post",
            html,
        )

    def test_unlisted_remote_post_hidden(self):
        self.create_remote_post(
            title="Unlisted Remote Post",
            visibility="UNLISTED",
        )

        html = self.get_feed()

        self.assertNotIn(
            "Unlisted Remote Post",
            html,
        )

    # ------------------------------------------
    # Recipient isolation
    # ------------------------------------------

    def test_public_post_visible_to_other_user(self):
        self.create_remote_post(
            title="Shared Public Post",
            visibility="PUBLIC",
            recipient=self.user,
        )

        html = self.get_feed(user=self.other_user)

        self.assertIn("Shared Public Post", html)

    def test_anonymous_user_cannot_see_inbox_posts(self):
        self.create_remote_post(
            title="Authenticated Only Post",
        )

        html = self.get_feed(
            user=AnonymousUser()
        )

        self.assertNotIn(
            "Authenticated Only Post",
            html,
        )

    # ------------------------------------------
    # Duplicate remote posts
    # ------------------------------------------

    def test_duplicate_remote_post_not_displayed_twice(self):
        item = self.create_remote_post(
            title="Unique Remote Post"
        )

        # Simulate receiving the same object again.
        RemoteInboxItem.objects.update_or_create(
            recipient=self.user,
            object_fqid=item.object_fqid,
            defaults={
                "sender_node": self.node,
                "author_fqid": self.remote_author,
                "object_type": "entry",
                "payload": item.payload,
            },
        )

        html = self.get_feed()

        self.assertEqual(
            html.count("Unique Remote Post"),
            1,
        )

    # ------------------------------------------
    # Sorting
    # ------------------------------------------

    def test_remote_posts_newest_first(self):
        now = timezone.now()

        self.create_remote_post(
            title="Older Remote Post",
            published=now - timedelta(days=2),
        )

        self.create_remote_post(
            title="Newer Remote Post",
            published=now,
        )

        html = self.get_feed()

        self.assertLess(
            html.index("Newer Remote Post"),
            html.index("Older Remote Post"),
        )

    # ------------------------------------------
    # Security
    # ------------------------------------------

    def test_remote_html_is_escaped(self):
        malicious = "<script>alert('XSS')</script>"

        self.create_remote_post(
            title="Security Test",
            content=malicious,
        )

        html = self.get_feed()

        # Raw script must never appear.
        self.assertNotIn(malicious, html)

        # Escaped content is safe to display.
        self.assertIn(
            "&lt;script&gt;",
            html,
        )

    def test_inactive_node_posts_are_hidden(self):
        self.create_remote_post(
            title="Inactive Node Post"
        )

        self.node.is_active = False
        self.node.save(update_fields=["is_active"])

        html = self.get_feed()

        self.assertNotIn(
            "Inactive Node Post",
            html,
        )

    def test_invalid_author_identity_is_hidden(self):
        item = self.create_remote_post(
            title="Invalid Author Post"
        )

        payload = dict(item.payload)
        payload["author"] = {
            "id": "https://another-node.example/api/authors/99",
            "displayName": "Fake Author",
        }

        item.payload = payload
        item.save(update_fields=["payload"])

        html = self.get_feed()

        self.assertNotIn(
            "Invalid Author Post",
            html,
        )



    def test_remote_post_detail_opens(self):
        item = self.create_remote_post(
            title="Andrej's Remote Post",
            content="Hello from Node B!",
        )

        self.client.force_login(self.user)

        response = self.client.get(
            reverse("remote_detail", kwargs={"item_id": item.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Andrej&#x27;s Remote Post")
        self.assertContains(response, "Hello from Node B!")

    def test_other_user_can_open_public_post(self):
        item = self.create_remote_post(
            visibility="PUBLIC",
        )

        self.client.force_login(self.other_user)

        response = self.client.get(
            reverse(
                "remote_detail",
                kwargs={"item_id": item.pk},
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_deleted_remote_post_detail_is_hidden(self):
        item = self.create_remote_post(visibility="DELETED")

        self.client.force_login(self.user)

        response = self.client.get(
            reverse("remote_detail", kwargs={"item_id": item.pk})
        )

        self.assertEqual(response.status_code, 404)


    def test_unlisted_post_visible_to_follower(self):
        self.follow_remote()

        self.create_remote_post(
            title="Followed Unlisted Post",
            visibility="UNLISTED",
        )

        self.assertIn(
            "Followed Unlisted Post",
            self.get_feed(),
        )

        self.assertIn(
            "Followed Unlisted Post",
            self.get_feed("following"),
        )

    def test_unlisted_post_hidden_after_unfollow(self):
        follow = self.follow_remote()

        self.create_remote_post(
            title="Unlisted Follow Test",
            visibility="UNLISTED",
        )

        self.assertIn(
            "Unlisted Follow Test",
            self.get_feed(),
        )

        follow.delete()

        self.assertNotIn(
            "Unlisted Follow Test",
            self.get_feed(),
        )

    def test_remote_markdown_rendered(self):
        item = self.create_remote_post(
            content="**Bold text** and *italic text*",
        )

        payload = dict(item.payload)
        payload["contentType"] = "text/markdown"

        item.payload = payload
        item.save(update_fields=["payload"])

        html = self.get_feed()

        self.assertIn("<strong>Bold text</strong>", html)
        self.assertIn("<em>italic text</em>", html)

    def test_remote_markdown_detail_rendered(self):
        item = self.create_remote_post(
            content="**Remote Markdown Detail**",
        )

        payload = dict(item.payload)
        payload["contentType"] = "text/markdown"

        item.payload = payload
        item.save(update_fields=["payload"])

        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "remote_detail",
                kwargs={"item_id": item.pk},
            )
        )

        self.assertContains(
            response,
            "<strong>Remote Markdown Detail</strong>",
        )

    def test_remote_markdown_script_is_safe(self):
        malicious = "<script>alert('XSS')</script>"

        item = self.create_remote_post(
            content=malicious,
        )

        payload = dict(item.payload)
        payload["contentType"] = "text/markdown"

        item.payload = payload
        item.save(update_fields=["payload"])

        html = self.get_feed()

        self.assertNotIn(malicious, html)

    def test_remote_markdown_unsafe_link(self):
        item = self.create_remote_post(
            content="[Click me](javascript:alert(1))",
        )

        payload = dict(item.payload)
        payload["contentType"] = "text/markdown"

        item.payload = payload
        item.save(update_fields=["payload"])

        html = self.get_feed()

        self.assertNotIn('href="javascript:', html)

    def test_missing_remote_author_name(self):
        item = self.create_remote_post()

        payload = dict(item.payload)
        payload["author"] = {
            "id": self.remote_author,
        }

        item.payload = payload
        item.save(update_fields=["payload"])

        html = self.get_feed()

        self.assertIn("Remote Author", html)

    def test_remote_author_username_fallback(self):
        item = self.create_remote_post()

        payload = dict(item.payload)
        payload["author"] = {
            "id": self.remote_author,
            "username": "RemoteUsername",
        }

        item.payload = payload
        item.save(update_fields=["payload"])

        self.assertIn(
            "RemoteUsername",
            self.get_feed(),
        )

    def test_invalid_remote_author_id_type(self):
        item = self.create_remote_post(
            title="Malformed Author Post",
        )

        payload = dict(item.payload)
        payload["author"] = {
            "id": 12345,
            "displayName": "Invalid Author",
        }

        item.payload = payload
        item.save(update_fields=["payload"])

        self.assertNotIn(
            "Malformed Author Post",
            self.get_feed(),
        )

    def test_invalid_remote_entry_identity(self):
        item = self.create_remote_post(
            title="Invalid Entry Identity",
        )

        payload = dict(item.payload)
        payload["id"] = (
            "https://another-node.example/api/authors/1/entries/2"
        )

        item.payload = payload
        item.save(update_fields=["payload"])

        self.assertNotIn(
            "Invalid Entry Identity",
            self.get_feed(),
        )

    def test_invalid_remote_timestamp(self):
        item = self.create_remote_post(
            title="Invalid Timestamp Post",
        )

        payload = dict(item.payload)
        payload["published"] = "invalid-date"

        item.payload = payload
        item.save(update_fields=["payload"])

        self.assertIn(
            "Invalid Timestamp Post",
            self.get_feed(),
        )

    def test_remote_entry_trailing_slash_duplicate(self):
        item = self.create_remote_post(
            title="Trailing Slash Duplicate",
        )

        payload = dict(item.payload)
        payload["id"] = item.object_fqid + "/"

        RemoteInboxItem.objects.create(
            recipient=self.user,
            sender_node=self.node,
            object_fqid=item.object_fqid + "/",
            author_fqid=item.author_fqid,
            object_type="entry",
            payload=payload,
        )

        html = self.get_feed()

        self.assertEqual(
            html.count("Trailing Slash Duplicate"),
            1,
        )

    def test_unlisted_detail_requires_follow(self):
        item = self.create_remote_post(
            visibility="UNLISTED",
        )

        self.client.force_login(self.user)

        url = reverse(
            "remote_detail",
            kwargs={"item_id": item.pk},
        )

        self.assertEqual(
            self.client.get(url).status_code,
            404,
        )

        self.follow_remote()

        self.assertEqual(
            self.client.get(url).status_code,
            200,
        )


    def test_other_user_cannot_open_friends_post(self):
        item = self.create_remote_post(
            visibility="FRIENDS",
        )

        self.client.force_login(self.other_user)

        response = self.client.get(
            reverse(
                "remote_detail",
                kwargs={"item_id": item.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_latest_remote_edit_across_inboxes(self):
        post_id = str(uuid4())

        self.create_remote_post(
            title="Old Version",
            post_id=post_id,
            recipient=self.user,
        )

        self.create_remote_post(
            title="Updated Version",
            post_id=post_id,
            recipient=self.other_user,
        )

        html = self.get_feed()

        self.assertIn("Updated Version", html)
        self.assertNotIn("Old Version", html)

    def test_remote_deletion_across_inboxes(self):
        post_id = str(uuid4())

        self.create_remote_post(
            title="Deleted Across Inboxes",
            post_id=post_id,
            recipient=self.user,
        )

        self.create_remote_post(
            title="Deleted Across Inboxes",
            post_id=post_id,
            recipient=self.other_user,
            visibility="DELETED",
        )

        self.assertNotIn(
            "Deleted Across Inboxes",
            self.get_feed(),
        )