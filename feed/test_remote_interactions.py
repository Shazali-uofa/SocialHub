
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.urls import reverse

from social.models import (
    Node,
    RemoteInboxItem,
    RemotePostLike,
    RemotePostComment,
    RemoteCommentLike,
)
from social.node_sender import NodeDeliveryError


User = get_user_model()


class RemoteInteractionTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="henil",
            password="test12345",
        )

        self.other_user = User.objects.create_user(
            username="otheruser",
            password="test12345",
        )

        self.local_fqid = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{self.user.pk}"
        )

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

        self.post = self.create_remote_post()

        self.like_url = reverse(
            "remote_like",
            kwargs={"item_id": self.post.pk},
        )

        self.comment_url = reverse(
            "remote_comment",
            kwargs={"item_id": self.post.pk},
        )

        self.client.force_login(self.user)

    def create_remote_post(self):
        fqid = (
            f"{self.remote_author}/entries/{uuid4()}"
        )

        payload = {
            "type": "entry",
            "id": fqid,
            "author": {
                "type": "author",
                "id": self.remote_author,
                "displayName": "Andrej",
            },
            "title": "Andrej Remote Post",
            "content": "Hello from Node B!",
            "contentType": "text/plain",
            "visibility": "PUBLIC",
        }

        return RemoteInboxItem.objects.create(
            recipient=self.user,
            sender_node=self.node,
            object_fqid=fqid,
            author_fqid=self.remote_author,
            object_type="entry",
            payload=payload,
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_like_delivered(self, mocked_send):
        response = self.client.post(self.like_url)

        self.assertEqual(response.status_code, 302)

        like = RemotePostLike.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertTrue(like.delivered)

        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.remote_author)
        self.assertEqual(payload["type"], "like")
        self.assertEqual(payload["object"], self.post.object_fqid)
        self.assertEqual(payload["author"]["id"], self.local_fqid)
        self.assertTrue(
            payload["id"].startswith(self.local_fqid + "/liked/")
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_duplicate_like(self, mocked_send):
        self.client.post(self.like_url)
        self.client.post(self.like_url)

        self.assertEqual(RemotePostLike.objects.count(), 1)
        mocked_send.assert_called_once()

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_comment_delivered(self, mocked_send):
        response = self.client.post(
            self.comment_url,
            {"comment": "Nice post!"},
        )

        self.assertEqual(response.status_code, 302)

        comment = RemotePostComment.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertEqual(comment.content, "Nice post!")
        self.assertTrue(comment.delivered)

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.remote_author)
        self.assertEqual(payload["type"], "comment")
        self.assertEqual(payload["entry"], self.post.object_fqid)
        self.assertEqual(payload["comment"], "Nice post!")
        self.assertEqual(payload["author"]["id"], self.local_fqid)
        self.assertTrue(
            payload["id"].startswith(self.local_fqid + "/commented/")
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_other_user_can_like_public_post(self, mocked_send):
        self.client.force_login(self.other_user)

        response = self.client.post(self.like_url)

        self.assertEqual(response.status_code, 302)
        mocked_send.assert_called_once()

        self.assertTrue(
            RemotePostLike.objects.filter(
                author=self.other_user,
                remote_post=self.post,
                delivered=True,
            ).exists()
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_other_user_can_comment_on_public_post(self, mocked_send):
        self.client.force_login(self.other_user)

        response = self.client.post(
            self.comment_url,
            {"comment": "Nice public post!"},
        )

        self.assertEqual(response.status_code, 302)
        mocked_send.assert_called_once()

        self.assertTrue(
            RemotePostComment.objects.filter(
                author=self.other_user,
                remote_post=self.post,
                delivered=True,
            ).exists()
        )
    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_deleted_post_cannot_be_liked(self, mocked_send):
        payload = dict(self.post.payload)
        payload["visibility"] = "DELETED"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        response = self.client.post(self.like_url)

        self.assertEqual(response.status_code, 404)
        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_empty_comment_rejected(self, mocked_send):
        response = self.client.post(
            self.comment_url,
            {"comment": "   "},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(RemotePostComment.objects.exists())
        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_long_comment_rejected(self, mocked_send):
        response = self.client.post(
            self.comment_url,
            {"comment": "A" * 5001},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(RemotePostComment.objects.exists())
        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox")
    def test_like_delivery_failure(self, mocked_send):
        mocked_send.side_effect = NodeDeliveryError("Offline")

        response = self.client.post(self.like_url)

        self.assertEqual(response.status_code, 302)

        like = RemotePostLike.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertFalse(like.delivered)

    @patch("feed.views.send_to_remote_inbox")
    def test_comment_delivery_failure(self, mocked_send):
        mocked_send.side_effect = NodeDeliveryError("Offline")

        response = self.client.post(
            self.comment_url,
            {"comment": "Testing delivery failure"},
        )

        self.assertEqual(response.status_code, 302)

        comment = RemotePostComment.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertFalse(comment.delivered)


    @patch("feed.views.send_to_remote_inbox", return_value=204)
    def test_like_http_204_success(self, mocked_send):
        response = self.client.post(self.like_url)

        self.assertEqual(response.status_code, 302)

        like = RemotePostLike.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertTrue(like.delivered)
        mocked_send.assert_called_once()

    @patch("feed.views.send_to_remote_inbox", return_value=204)
    def test_comment_http_204_success(self, mocked_send):
        response = self.client.post(
            self.comment_url,
            {"comment": "HTTP 204 comment"},
        )

        self.assertEqual(response.status_code, 302)

        comment = RemotePostComment.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertTrue(comment.delivered)
        mocked_send.assert_called_once()

    @patch("feed.views.send_to_remote_inbox")
    def test_failed_like_can_be_retried(self, mocked_send):
        mocked_send.side_effect = [
            NodeDeliveryError("Offline"),
            201,
        ]

        self.client.post(self.like_url)

        like = RemotePostLike.objects.get(
            author=self.user,
            remote_post=self.post,
        )

        self.assertFalse(like.delivered)

        self.client.post(self.like_url)

        like.refresh_from_db()

        self.assertTrue(like.delivered)
        self.assertEqual(RemotePostLike.objects.count(), 1)
        self.assertEqual(mocked_send.call_count, 2)

        first_payload = mocked_send.call_args_list[0].args[1]
        second_payload = mocked_send.call_args_list[1].args[1]

        # A retried like must preserve its original identity.
        self.assertEqual(
            first_payload["id"],
            second_payload["id"],
        )

    @patch("feed.views.send_to_remote_inbox")
    def test_unlisted_post_cannot_be_liked_without_follow(
        self,
        mocked_send,
    ):
        payload = dict(self.post.payload)
        payload["visibility"] = "UNLISTED"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        response = self.client.post(self.like_url)

        self.assertEqual(response.status_code, 404)
        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox")
    def test_unlisted_post_cannot_be_commented_without_follow(
        self,
        mocked_send,
    ):
        payload = dict(self.post.payload)
        payload["visibility"] = "UNLISTED"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        response = self.client.post(
            self.comment_url,
            {"comment": "Unauthorized comment"},
        )

        self.assertEqual(response.status_code, 404)
        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_like_preserves_remote_entry_trailing_slash(
        self,
        mocked_send,
    ):
        payload = dict(self.post.payload)
        payload["id"] = self.post.object_fqid + "/"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        self.client.post(self.like_url)

        sent_payload = mocked_send.call_args.args[1]

        self.assertEqual(
            sent_payload["object"],
            payload["id"],
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    def test_comment_preserves_remote_entry_trailing_slash(
        self,
        mocked_send,
    ):
        payload = dict(self.post.payload)
        payload["id"] = self.post.object_fqid + "/"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        self.client.post(
            self.comment_url,
            {"comment": "Trailing slash test"},
        )

        sent_payload = mocked_send.call_args.args[1]

        self.assertEqual(
            sent_payload["entry"],
            payload["id"],
        )


    def create_remote_comment(self):
        """Create a sample remote comment payload."""

        return {
            "type": "comment",
            "id": f"{self.remote_author}/commented/{uuid4()}",
            "author": {
                "type": "author",
                "id": self.remote_author,
                "displayName": "Andrej",
            },
            "entry": self.post.object_fqid,
            "comment": "Testing remote comments!",
            "contentType": "text/plain",
            "published": "2026-11-29T12:00:00Z",
        }

    def remote_comment_like_url(self):
        return reverse(
            "remote_comment_like",
            kwargs={"item_id": self.post.pk},
        )

    @patch("feed.views.fetch_remote_comments")
    def test_remote_comments_displayed(self, mocked_fetch):
        comment = self.create_remote_comment()
        mocked_fetch.return_value = [comment]

        response = self.client.get(
            reverse(
                "remote_detail",
                kwargs={"item_id": self.post.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, comment["comment"])
        self.assertContains(response, "Like Comment")
        mocked_fetch.assert_called_once_with(
            self.post.object_fqid
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    @patch("feed.views.fetch_remote_comments")
    def test_remote_comment_like_delivered(
        self, mocked_fetch, mocked_send
    ):
        comment = self.create_remote_comment()
        mocked_fetch.return_value = [comment]

        response = self.client.post(
            self.remote_comment_like_url(),
            {"comment_id": comment["id"]},
        )

        self.assertEqual(response.status_code, 302)

        like = RemoteCommentLike.objects.get(
            author=self.user,
            comment_fqid=comment["id"],
        )

        self.assertTrue(like.delivered)
        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.remote_author)
        self.assertEqual(payload["type"], "like")
        self.assertEqual(payload["object"], comment["id"])
        self.assertEqual(
            payload["author"]["id"],
            self.local_fqid,
        )

        self.assertTrue(
            payload["id"].startswith(
                self.local_fqid + "/liked/"
            )
        )

    @patch("feed.views.send_to_remote_inbox", return_value=201)
    @patch("feed.views.fetch_remote_comments")
    def test_duplicate_remote_comment_like(
        self, mocked_fetch, mocked_send
    ):
        comment = self.create_remote_comment()
        mocked_fetch.return_value = [comment]

        for _ in range(2):
            self.client.post(
                self.remote_comment_like_url(),
                {"comment_id": comment["id"]},
            )

        self.assertEqual(
            RemoteCommentLike.objects.count(), 1
        )

        mocked_send.assert_called_once()

    @patch("feed.views.send_to_remote_inbox")
    @patch("feed.views.fetch_remote_comments")
    def test_remote_comment_like_retry(
        self, mocked_fetch, mocked_send
    ):
        comment = self.create_remote_comment()
        mocked_fetch.return_value = [comment]

        mocked_send.side_effect = [
            NodeDeliveryError("Offline"),
            201,
        ]

        self.client.post(
            self.remote_comment_like_url(),
            {"comment_id": comment["id"]},
        )

        like = RemoteCommentLike.objects.get(
            author=self.user,
            comment_fqid=comment["id"],
        )

        self.assertFalse(like.delivered)

        self.client.post(
            self.remote_comment_like_url(),
            {"comment_id": comment["id"]},
        )

        like.refresh_from_db()

        self.assertTrue(like.delivered)
        self.assertEqual(
            RemoteCommentLike.objects.count(), 1
        )
        self.assertEqual(mocked_send.call_count, 2)

        first_payload = mocked_send.call_args_list[0].args[1]
        second_payload = mocked_send.call_args_list[1].args[1]

        self.assertEqual(
            first_payload["id"],
            second_payload["id"],
        )

    @patch("feed.views.send_to_remote_inbox")
    @patch("feed.views.fetch_remote_comments")
    def test_unknown_remote_comment_rejected(
        self, mocked_fetch, mocked_send
    ):
        mocked_fetch.return_value = []

        response = self.client.post(
            self.remote_comment_like_url(),
            {
                "comment_id":
                    f"{self.remote_author}/commented/{uuid4()}"
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            RemoteCommentLike.objects.exists()
        )

        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox")
    @patch("feed.views.fetch_remote_comments")
    def test_comment_from_wrong_entry_rejected(
        self, mocked_fetch, mocked_send
    ):
        comment = self.create_remote_comment()

        comment["entry"] = (
            f"{self.remote_author}/entries/{uuid4()}"
        )

        mocked_fetch.return_value = [comment]

        response = self.client.post(
            self.remote_comment_like_url(),
            {"comment_id": comment["id"]},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            RemoteCommentLike.objects.exists()
        )

        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox")
    @patch("feed.views.fetch_remote_comments")
    def test_unauthorized_remote_comment_like(
        self, mocked_fetch, mocked_send
    ):
        comment = self.create_remote_comment()

        payload = dict(self.post.payload)
        payload["visibility"] = "FRIENDS"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        self.client.force_login(self.other_user)

        response = self.client.post(
            self.remote_comment_like_url(),
            {"comment_id": comment["id"]},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            RemoteCommentLike.objects.exists()
        )

        mocked_fetch.assert_not_called()
        mocked_send.assert_not_called()

    @patch("feed.views.send_to_remote_inbox")
    @patch("feed.views.fetch_remote_comments")
    def test_deleted_entry_comment_cannot_be_liked(
        self, mocked_fetch, mocked_send
    ):
        comment = self.create_remote_comment()

        payload = dict(self.post.payload)
        payload["visibility"] = "DELETED"

        self.post.payload = payload
        self.post.save(update_fields=["payload"])

        response = self.client.post(
            self.remote_comment_like_url(),
            {"comment_id": comment["id"]},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            RemoteCommentLike.objects.exists()
        )

        mocked_fetch.assert_not_called()
        mocked_send.assert_not_called()