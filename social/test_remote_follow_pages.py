from unittest.mock import patch
import base64
from urllib.parse import quote
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from .models import Follow, Node
from .node_sender import NodeDeliveryError
from .viewer_context import user_fqid

REMOTE_NODE = "https://remote.example.com"
REMOTE = f"{REMOTE_NODE}/api/authors/1"


class RemoteFollowPageTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("alice", password="pw-12345!")
        self.client.force_login(self.user)
        self.me = user_fqid(self.user)
        #a trusted remote node, like the one the admin adds
        Node.objects.create(
            url=REMOTE_NODE,
            username="remote",
            password_hash=make_password("remotepass"),
            is_active=True,
        )

    #follow_remote

    @patch("social.follow_pages.send_to_remote_inbox", return_value=201)
    def test_follow_remote_sends_request_and_saves_row(self, send):
        r = self.client.post(reverse("friends:follow_remote"), {"remote_url": REMOTE})
        self.assertEqual(r.status_code, 302)
        row = Follow.objects.get(actor_fqid=self.me, object_fqid=REMOTE)
        self.assertEqual(row.state, Follow.REQUESTING)
        send.assert_called_once()
        self.assertEqual(send.call_args[0][0], REMOTE)

    @patch("social.follow_pages.send_to_remote_inbox", return_value=201)
    def test_follow_remote_rejects_unknown_node(self, send):
        self.client.post(reverse("friends:follow_remote"),
                         {"remote_url": "https://stranger.example.com/api/authors/1"})
        self.assertFalse(Follow.objects.exists())
        send.assert_not_called()

    @patch("social.follow_pages.send_to_remote_inbox", return_value=201)
    def test_follow_remote_rejects_bad_url_shape(self, send):
        self.client.post(reverse("friends:follow_remote"),
                         {"remote_url": f"{REMOTE_NODE}/posts/1"})
        self.assertFalse(Follow.objects.exists())
        send.assert_not_called()

    @patch("social.follow_pages.send_to_remote_inbox", return_value=201)
    def test_follow_remote_rejects_http(self, send):
        self.client.post(reverse("friends:follow_remote"),
                         {"remote_url": "http://remote.example.com/api/authors/1"})
        self.assertFalse(Follow.objects.exists())
        send.assert_not_called()

    @patch("social.follow_pages.send_to_remote_inbox",
           side_effect=NodeDeliveryError("offline"))
    def test_follow_remote_offline_shows_error(self, send):
        r = self.client.post(reverse("friends:follow_remote"), {"remote_url": REMOTE})
        self.assertEqual(r.status_code, 302)
        msgs = [str(m) for m in get_messages(r.wsgi_request)]
        self.assertTrue(any("failed" in m for m in msgs))

    def test_follow_remote_requires_login(self):
        self.client.logout()
        r = self.client.post(reverse("friends:follow_remote"), {"remote_url": REMOTE})
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r.url)
        self.assertFalse(Follow.objects.exists())

    def test_follow_remote_get_not_allowed(self):
        r = self.client.get(reverse("friends:follow_remote"))
        self.assertEqual(r.status_code, 405)

    #respond_remote

    def pending(self):
        #a remote author asked to follow me
        return Follow.objects.create(actor_fqid=REMOTE, object_fqid=self.me,
                                     state=Follow.REQUESTING)

    def test_approve_remote_request(self):
        self.pending()
        self.client.post(reverse("friends:respond_remote"),
                         {"actor_fqid": REMOTE, "action": "approve"})
        row = Follow.objects.get(actor_fqid=REMOTE, object_fqid=self.me)
        self.assertEqual(row.state, Follow.ACCEPTED)

    def test_deny_remote_request(self):
        self.pending()
        self.client.post(reverse("friends:respond_remote"),
                         {"actor_fqid": REMOTE, "action": "deny"})
        row = Follow.objects.get(actor_fqid=REMOTE, object_fqid=self.me)
        self.assertEqual(row.state, Follow.REJECTED)

    def test_respond_without_request_is_404(self):
        r = self.client.post(reverse("friends:respond_remote"),
                             {"actor_fqid": REMOTE, "action": "approve"})
        self.assertEqual(r.status_code, 404)

    def test_respond_bad_action_is_404(self):
        self.pending()
        r = self.client.post(reverse("friends:respond_remote"),
                             {"actor_fqid": REMOTE, "action": "hack"})
        self.assertEqual(r.status_code, 404)
        row = Follow.objects.get(actor_fqid=REMOTE, object_fqid=self.me)
        self.assertEqual(row.state, Follow.REQUESTING)

    #unfollow_remote

    @patch("social.follow_pages.remove_remote_follower")
    @patch("social.follow_pages.send_to_remote_inbox", return_value=200)
    def test_unfollow_remote_deletes_row_and_tells_remote(self, send, remove):
        Follow.objects.create(
            actor_fqid=self.me,
            object_fqid=REMOTE,
            state=Follow.ACCEPTED,
        )

        r = self.client.post(
            reverse("friends:unfollow_remote"),
            {"remote_fqid": REMOTE},
        )

        self.assertEqual(r.status_code, 302)

        self.assertFalse(Follow.objects.filter(
            actor_fqid=self.me,
            object_fqid=REMOTE,
        ).exists())

        send.assert_called_once()

        recipient, payload = send.call_args.args

        self.assertEqual(recipient, REMOTE)
        self.assertEqual(payload["type"], "unfollow")

        remove.assert_not_called()

    @patch("social.follow_pages.remove_remote_follower", return_value=True)
    @patch("social.follow_pages.send_to_remote_inbox")
    def test_unfollow_remote_delete_fallback(self, send, remove):
        from urllib.error import HTTPError
        from social.node_sender import NodeDeliveryError

        error = NodeDeliveryError("Unsupported object type")
        error.__cause__ = HTTPError(
            REMOTE, 400, "Bad Request", None, None
        )
        send.side_effect = error

        Follow.objects.create(
            actor_fqid=self.me,
            object_fqid=REMOTE,
            state=Follow.ACCEPTED,
        )

        r = self.client.post(
            reverse("friends:unfollow_remote"),
            {"remote_fqid": REMOTE},
        )

        self.assertEqual(r.status_code, 302)
        remove.assert_called_once_with(REMOTE, self.me)

        self.assertFalse(Follow.objects.filter(
            actor_fqid=self.me,
            object_fqid=REMOTE,
        ).exists())

    @patch("social.follow_pages.remove_remote_follower")
    @patch("social.follow_pages.send_to_remote_inbox")
    def test_unfollow_remote_offline_still_unfollows(self, send, remove):
        from social.node_sender import NodeDeliveryError

        send.side_effect = NodeDeliveryError("Remote node offline")

        Follow.objects.create(
            actor_fqid=self.me,
            object_fqid=REMOTE,
            state=Follow.ACCEPTED,
        )

        r = self.client.post(
            reverse("friends:unfollow_remote"),
            {"remote_fqid": REMOTE},
        )

        self.assertFalse(Follow.objects.filter(
            actor_fqid=self.me,
            object_fqid=REMOTE,
        ).exists())

        msgs = [str(m) for m in get_messages(r.wsgi_request)]

        self.assertTrue(
            any("could not be updated" in m for m in msgs)
        )

        remove.assert_not_called()

    def test_unfollow_remote_not_following_is_404(self):
        r = self.client.post(reverse("friends:unfollow_remote"), {"remote_fqid": REMOTE})
        self.assertEqual(r.status_code, 404)

OTHER = "https://other.example.com/api/authors/5"


class NodeUnfollowApiTests(TestCase):
    #a remote node tells us its author unfollowed one of ours
    def setUp(self):
        self.user = get_user_model().objects.create_user("bob", password="pw-12345!")
        self.me = user_fqid(self.user)
        Node.objects.create(
            url=REMOTE_NODE,
            username="remote",
            password_hash=make_password("remotepass"),
            is_active=True,
        )
        self.auth = "Basic " + base64.b64encode(b"remote:remotepass").decode()

    def url(self, follower):
        return f"/api/authors/{self.user.pk}/followers/{quote(follower, safe='')}"

    def test_node_removes_its_own_author(self):
        Follow.objects.create(actor_fqid=REMOTE, object_fqid=self.me, state=Follow.ACCEPTED)
        r = self.client.delete(self.url(REMOTE), HTTP_AUTHORIZATION=self.auth)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Follow.objects.filter(actor_fqid=REMOTE).exists())

    def test_node_removes_pending_request_without_rejecting(self):
        Follow.objects.create(actor_fqid=REMOTE, object_fqid=self.me, state=Follow.REQUESTING)
        r = self.client.delete(self.url(REMOTE), HTTP_AUTHORIZATION=self.auth)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Follow.objects.filter(actor_fqid=REMOTE).exists())

    def test_node_cannot_remove_another_nodes_author(self):
        Follow.objects.create(actor_fqid=OTHER, object_fqid=self.me, state=Follow.ACCEPTED)
        r = self.client.delete(self.url(OTHER), HTTP_AUTHORIZATION=self.auth)
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Follow.objects.filter(actor_fqid=OTHER).exists())

    def test_node_cannot_approve(self):
        Follow.objects.create(actor_fqid=REMOTE, object_fqid=self.me, state=Follow.REQUESTING)
        r = self.client.put(self.url(REMOTE), HTTP_AUTHORIZATION=self.auth)
        self.assertEqual(r.status_code, 403)
        row = Follow.objects.get(actor_fqid=REMOTE)
        self.assertEqual(row.state, Follow.REQUESTING)

    def test_wrong_node_password_is_401(self):
        Follow.objects.create(actor_fqid=REMOTE, object_fqid=self.me, state=Follow.ACCEPTED)
        bad = "Basic " + base64.b64encode(b"remote:wrong").decode()
        r = self.client.delete(self.url(REMOTE), HTTP_AUTHORIZATION=bad)
        self.assertEqual(r.status_code, 401)
        self.assertTrue(Follow.objects.filter(actor_fqid=REMOTE).exists())