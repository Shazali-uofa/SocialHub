
import base64
import json
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.urls import reverse

from .models import (
    Entry,
    Comment,
    Like,
    Node,
    RemoteInboxItem,
)


User = get_user_model()


class RemoteInteractionsDisplayTests(TestCase):
    """
    Test receiving and displaying remote Likes and Comments.

    Covers:
    - Remote Like counts
    - Remote Comment counts
    - Remote Comment display
    - Local and remote interactions together
    - Correct post matching
    - Duplicate delivery
    - Authentication
    - Invalid remote objects
    - HTML escaping
    """

    def setUp(self):
        # Local author who owns the posts
        self.author = User.objects.create_user(
            username="henil",
            password="test-password-123",
        )

        # Another local user for local interactions
        self.local_user = User.objects.create_user(
            username="localuser",
            password="test-password-123",
        )

        self.local_author_fqid = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{self.author.pk}"
        )

        # Create two separate local posts
        self.entry = Entry.objects.create(
            author=self.author,
            title="First Post",
            content="Hello from Node A",
            content_type=Entry.ContentType.PLAIN,
            visibility=Entry.Visibility.PUBLIC,
        )

        self.entry.fqid = (
            f"{self.local_author_fqid}"
            f"/entries/{self.entry.pk}"
        )
        self.entry.save(update_fields=["fqid"])

        self.other_entry = Entry.objects.create(
            author=self.author,
            title="Second Post",
            content="Another post",
            content_type=Entry.ContentType.PLAIN,
            visibility=Entry.Visibility.PUBLIC,
        )

        self.other_entry.fqid = (
            f"{self.local_author_fqid}"
            f"/entries/{self.other_entry.pk}"
        )
        self.other_entry.save(update_fields=["fqid"])

        # Simulated trusted remote node
        self.remote_node_url = "https://remote.example.com"
        self.remote_author = (
            f"{self.remote_node_url}/api/authors/5"
        )
        self.node_username = "test_node"
        self.node_password = "test-node-password"

        self.node = Node.objects.create(
            url=self.remote_node_url,
            username=self.node_username,
            password_hash=make_password(
                self.node_password
            ),
            is_active=True,
        )

        # Django page and inbox endpoints
        self.detail_url = reverse(
            "social:detail",
            kwargs={
                "author_serial": self.author.pk,
                "entry_id": self.entry.pk,
            },
        )
        self.inbox_url = (
            f"/api/authors/{self.author.pk}/inbox"
        )

        # Node Basic Authentication
        credentials = base64.b64encode(
            (
                f"{self.node_username}:"
                f"{self.node_password}"
            ).encode("utf-8")
        ).decode("ascii")

        self.node_auth = f"Basic {credentials}"

    # --------------------------------------------------
    # Helpers
    # --------------------------------------------------

    def like_payload(self, entry=None, object_id=None):
        entry = entry or self.entry

        return {
            "type": "like",
            "id": object_id or (
                f"{self.remote_author}/liked/{uuid4()}"
            ),
            "author": {
                "type": "author",
                "id": self.remote_author,
                "displayName": "Andrej",
            },
            "object": entry.fqid,
        }

    def comment_payload(
        self,
        entry=None,
        text="Nice post!",
        object_id=None,
    ):
        entry = entry or self.entry

        return {
            "type": "comment",
            "id": object_id or (
                f"{self.remote_author}/commented/{uuid4()}"
            ),
            "author": {
                "type": "author",
                "id": self.remote_author,
                "displayName": "Andrej",
            },
            "comment": text,
            "entry": entry.fqid,
        }

    def send_remote(self, payload, authenticated=True):
        headers = {}

        if authenticated:
            headers["HTTP_AUTHORIZATION"] = self.node_auth

        return self.client.post(
            self.inbox_url,
            data=json.dumps(payload),
            content_type="application/json",
            **headers,
        )

    def open_post(self):
        return self.client.get(self.detail_url)

    def save_remote(self, payload):
        return RemoteInboxItem.objects.create(
            recipient=self.author,
            sender_node=self.node,
            object_fqid=payload["id"],
            author_fqid=self.remote_author,
            object_type=payload["type"],
            payload=payload,
        )

    # --------------------------------------------------
    # Remote Like tests
    # --------------------------------------------------

    def test_remote_like_is_stored(self):
        response = self.send_remote(
            self.like_payload()
        )

        self.assertEqual(response.status_code, 201)

        self.assertEqual(
            RemoteInboxItem.objects.filter(
                object_type="like"
            ).count(),
            1,
        )

    def test_remote_like_increases_count(self):
        self.save_remote(self.like_payload())

        response = self.open_post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["total_likes"],
            1,
        )

        self.assertContains(response, "1 like")

    def test_multiple_remote_likes(self):
        for _ in range(3):
            self.save_remote(self.like_payload())

        response = self.open_post()

        self.assertEqual(
            response.context["total_likes"],
            3,
        )

        self.assertContains(response, "3 likes")

    def test_local_and_remote_likes_combined(self):
        # One local Like
        Like.objects.create(
            author=self.local_user,
            entry=self.entry,
        )

        # Two remote Likes
        self.save_remote(self.like_payload())
        self.save_remote(self.like_payload())

        response = self.open_post()

        self.assertEqual(
            response.context["total_likes"],
            3,
        )

    def test_like_for_other_post_not_counted(self):
        self.save_remote(
            self.like_payload(entry=self.other_entry)
        )

        response = self.open_post()

        self.assertEqual(
            response.context["total_likes"],
            0,
        )

    # --------------------------------------------------
    # Remote Comment tests
    # --------------------------------------------------

    def test_remote_comment_is_stored(self):
        response = self.send_remote(
            self.comment_payload()
        )

        self.assertEqual(response.status_code, 201)

        self.assertEqual(
            RemoteInboxItem.objects.filter(
                object_type="comment"
            ).count(),
            1,
        )

    def test_remote_comment_increases_count(self):
        self.save_remote(self.comment_payload())

        response = self.open_post()

        self.assertEqual(
            response.context["total_comments"],
            1,
        )

        self.assertContains(response, "Comments (1)")

    def test_remote_comment_text_displayed(self):
        self.save_remote(
            self.comment_payload(
                text="Hello Henil from Node B!"
            )
        )

        response = self.open_post()

        self.assertContains(
            response,
            "Hello Henil from Node B!",
        )

    def test_remote_author_name_displayed(self):
        self.save_remote(self.comment_payload())

        response = self.open_post()

        self.assertContains(response, "Andrej")
        self.assertContains(response, "Nice post!")

    def test_local_and_remote_comments_combined(self):
        Comment.objects.create(
            entry=self.entry,
            author=self.local_user,
            content="Local comment!",
            content_type="text/plain",
        )

        self.save_remote(
            self.comment_payload(
                text="Remote comment!"
            )
        )

        response = self.open_post()

        self.assertEqual(
            response.context["total_comments"],
            2,
        )

        self.assertContains(response, "Local comment!")
        self.assertContains(response, "Remote comment!")
        self.assertContains(response, "Comments (2)")

    def test_comment_for_other_post_not_displayed(self):
        self.save_remote(
            self.comment_payload(
                entry=self.other_entry,
                text="Comment on another post",
            )
        )

        response = self.open_post()

        self.assertEqual(
            response.context["total_comments"],
            0,
        )

        self.assertNotContains(
            response,
            "Comment on another post",
        )

    def test_empty_comments_message(self):
        response = self.open_post()

        self.assertContains(
            response,
            "No comments yet. Be the first to comment!",
        )

    def test_no_empty_message_when_remote_comment_exists(self):
        self.save_remote(self.comment_payload())

        response = self.open_post()

        self.assertNotContains(
            response,
            "No comments yet. Be the first to comment!",
        )

    # --------------------------------------------------
    # Duplicate delivery tests
    # --------------------------------------------------

    def test_duplicate_like_does_not_increase_count(self):
        payload = self.like_payload()

        first = self.send_remote(payload)
        second = self.send_remote(payload)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)

        response = self.open_post()

        self.assertEqual(
            response.context["total_likes"],
            1,
        )

    def test_duplicate_comment_does_not_increase_count(self):
        payload = self.comment_payload()

        first = self.send_remote(payload)
        second = self.send_remote(payload)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)

        response = self.open_post()

        self.assertEqual(
            response.context["total_comments"],
            1,
        )

    # --------------------------------------------------
    # Authentication tests
    # --------------------------------------------------

    def test_unauthenticated_remote_like_rejected(self):
        response = self.send_remote(
            self.like_payload(),
            authenticated=False,
        )

        self.assertEqual(response.status_code, 401)

        self.assertEqual(
            RemoteInboxItem.objects.count(),
            0,
        )

    def test_unauthenticated_remote_comment_rejected(self):
        response = self.send_remote(
            self.comment_payload(),
            authenticated=False,
        )

        self.assertEqual(response.status_code, 401)

        self.assertEqual(
            RemoteInboxItem.objects.count(),
            0,
        )

    def test_invalid_remote_like_rejected(self):
        payload = self.like_payload()
        payload.pop("object")

        response = self.send_remote(payload)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            RemoteInboxItem.objects.count(),
            0,
        )

    def test_invalid_remote_comment_rejected(self):
        payload = self.comment_payload()
        payload.pop("entry")

        response = self.send_remote(payload)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            RemoteInboxItem.objects.count(),
            0,
        )

    # --------------------------------------------------
    # Security and isolation tests
    # --------------------------------------------------

    def test_remote_comment_html_is_escaped(self):
        malicious_text = "<script>alert(1)</script>"

        self.save_remote(
            self.comment_payload(
                text=malicious_text
            )
        )

        response = self.open_post()

        self.assertEqual(response.status_code, 200)

        # Django must escape remote comment text.
        self.assertContains(
            response,
            "&lt;script&gt;alert(1)&lt;/script&gt;",
        )

        self.assertNotContains(
            response,
            malicious_text,
        )

    def test_remote_comment_for_other_author_not_displayed(self):
        other_author = User.objects.create_user(
            username="otherauthor",
            password="test-password-123",
        )

        payload = self.comment_payload(
            text="Private to another recipient"
        )

        RemoteInboxItem.objects.create(
            recipient=other_author,
            sender_node=self.node,
            object_fqid=payload["id"],
            author_fqid=self.remote_author,
            object_type="comment",
            payload=payload,
        )

        response = self.open_post()

        self.assertEqual(
            response.context["total_comments"],
            0,
        )

        self.assertNotContains(
            response,
            "Private to another recipient",
        )

    def test_remote_like_for_other_author_not_counted(self):
        other_author = User.objects.create_user(
            username="differentauthor",
            password="test-password-123",
        )

        payload = self.like_payload()

        RemoteInboxItem.objects.create(
            recipient=other_author,
            sender_node=self.node,
            object_fqid=payload["id"],
            author_fqid=self.remote_author,
            object_type="like",
            payload=payload,
        )

        response = self.open_post()

        self.assertEqual(
            response.context["total_likes"],
            0,
        )
