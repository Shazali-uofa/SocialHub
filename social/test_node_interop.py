# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
import base64
import os
from io import BytesIO
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import quote

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.urls import reverse

from .admin import NodeAdminForm
from .models import Comment, Entry, Follow, Like, Node, RemoteInboxItem
from .node_crypto import encrypt_password
from .node_sender import (
    NodeDeliveryError,
    deliver_entry_to_remote_inboxes,
    remote_has_follower,
    send_to_remote_inbox,
)
from .viewer_context import user_fqid

REMOTE_NODE = "https://remote.example.com"
REMOTE = f"{REMOTE_NODE}/api/authors/1"


def basic(username, password):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def reply(status, body=b""):
    #what opener.open() gives back for a successful response
    response = MagicMock()
    response.status = status
    response.read.return_value = body
    cm = MagicMock()
    cm.__enter__.return_value = response
    return cm


def http_error(code):
    return HTTPError("https://x", code, "error", {}, BytesIO(b""))


class WithKey(TestCase):
    def setUp(self):
        key = patch.dict(
            os.environ, {"NODE_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        )
        key.start()
        self.addCleanup(key.stop)
        self.user = get_user_model().objects.create_user("alice", password="pw-12345!")
        self.me = user_fqid(self.user)
        self.node = Node.objects.create(
            url=REMOTE_NODE,
            username="remote",
            password_hash=make_password("remotepass"),
            outgoing_username="us",
            outgoing_password_encrypted=encrypt_password("ourpass"),
        )


class ApiEndpointsTests(WithKey):
    #these answered 500 because of names that were never imported

    def setUp(self):
        super().setUp()
        self.entry = Entry.objects.create(
            author=self.user, title="t", content="c",
        )
        Comment.objects.create(entry=self.entry, author=self.user, content="hi")
        Like.objects.create(author=self.user, entry=self.entry)

    def test_entry_by_fqid(self):
        r = self.client.get("/api/entries/" + quote(self.entry.fqid, safe=""))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["id"], self.entry.fqid)

    def test_commented_and_liked_lists(self):
        for name, key in (("commented", "comments"), ("liked", "items")):
            r = self.client.get(f"/api/authors/{self.user.pk}/{name}")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(r.data[key]), 1)

    def test_stream_api(self):
        self.client.force_login(self.user)
        r = self.client.get(f"/api/authors/{self.user.pk}/stream")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)

    def test_friends_only_comment_hidden_from_strangers(self):
        self.entry.visibility = Entry.Visibility.FRIENDS
        self.entry.save()
        r = self.client.get(f"/api/authors/{self.user.pk}/commented")
        self.assertEqual(r.data["comments"], [])


class NodeAuthTests(WithKey):
    def test_node_login_works_on_read_endpoints(self):
        auth = basic("remote", "remotepass")
        for url in (
            f"/api/authors/{self.user.pk}/",
            "/api/authors/",
            f"/api/authors/{self.user.pk}/entries/",
            f"/api/authors/{self.user.pk}/followers",
        ):
            r = self.client.get(url, HTTP_AUTHORIZATION=auth)
            self.assertEqual(r.status_code, 200, url)

    def test_bad_login_is_refused(self):
        r = self.client.get(
            f"/api/authors/{self.user.pk}/",
            HTTP_AUTHORIZATION=basic("remote", "wrong"),
        )
        self.assertIn(r.status_code, (401, 403))

    def test_disabled_node_is_refused(self):
        self.node.is_active = False
        self.node.save()
        r = self.client.get(
            f"/api/authors/{self.user.pk}/followers",
            HTTP_AUTHORIZATION=basic("remote", "remotepass"),
        )
        self.assertIn(r.status_code, (401, 403))

    def test_node_cannot_write_as_a_user(self):
        r = self.client.post(
            f"/api/authors/{self.user.pk}/entries/",
            {"title": "x", "content": "y", "contentType": "text/plain"},
            content_type="application/json",
            HTTP_AUTHORIZATION=basic("remote", "remotepass"),
        )
        self.assertIn(r.status_code, (401, 403))
        self.assertFalse(Entry.objects.exists())

    def test_local_user_basic_auth_still_works(self):
        r = self.client.get(
            f"/api/authors/{self.user.pk}/following",
            HTTP_AUTHORIZATION=basic("alice", "pw-12345!"),
        )
        self.assertEqual(r.status_code, 200)

    def test_two_nodes_sharing_a_username(self):
        other = Node.objects.create(
            url="https://other.example.com",
            username="remote",
            password_hash=make_password("otherpass"),
        )
        actor = "https://other.example.com/api/authors/9"
        r = self.client.post(
            f"/api/authors/{self.user.pk}/inbox",
            {"type": "follow", "actor": {"id": actor}, "object": {"id": self.me}},
            content_type="application/json",
            HTTP_AUTHORIZATION=basic("remote", "otherpass"),
        )
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Follow.objects.filter(actor_fqid=actor).exists())
        self.assertTrue(other.pk)

    def test_admin_refuses_duplicate_username(self):
        form = NodeAdminForm({
            "url": "https://third.example.com",
            "username": "remote",
            "password": "x",
            "is_active": True,
        })
        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)

    def test_removing_a_node_removes_what_it_sent(self):
        RemoteInboxItem.objects.create(
            recipient=self.user,
            sender_node=self.node,
            object_fqid=REMOTE + "/entries/1",
            author_fqid=REMOTE,
            object_type="entry",
            payload={},
        )
        self.node.delete()
        self.assertFalse(RemoteInboxItem.objects.exists())


@patch("social.node_sender.build_opener")
class FollowPollTests(WithKey):
    #how we learn that another node approved our follow request

    def opened(self, opener):
        return [c[0][0].full_url for c in opener.return_value.open.call_args_list]

    def test_any_200_counts_as_following(self, opener):
        opener.return_value.open.return_value = reply(200, b'{"is_follower": true}')
        self.assertIs(remote_has_follower(REMOTE, self.me), True)

    def test_empty_200_counts_as_following(self, opener):
        opener.return_value.open.return_value = reply(200)
        self.assertIs(remote_has_follower(REMOTE, self.me), True)

    def test_answer_about_someone_else_is_not_trusted(self, opener):
        opener.return_value.open.return_value = reply(
            200, b'{"id": "https://remote.example.com/api/authors/77"}'
        )
        self.assertIsNone(remote_has_follower(REMOTE, self.me))

    def test_redirect_tries_the_slash_form_without_following(self, opener):
        opener.return_value.open.side_effect = [http_error(301), reply(200)]
        self.assertIs(remote_has_follower(REMOTE, self.me), True)
        first, second = self.opened(opener)
        self.assertEqual(second, first + "/")

    def test_404_everywhere_means_not_a_follower(self, opener):
        opener.return_value.open.side_effect = lambda *a, **k: (_ for _ in ()).throw(http_error(404))
        self.assertIs(remote_has_follower(REMOTE, self.me), False)

    def test_server_error_is_unknown(self, opener):
        opener.return_value.open.side_effect = http_error(500)
        self.assertIsNone(remote_has_follower(REMOTE, self.me))


class KeyProblemTests(WithKey):
    #a missing or changed NODE_ENCRYPTION_KEY must not give a server error

    def lose_key(self):
        patch.dict(os.environ, {"NODE_ENCRYPTION_KEY": ""}).start()
        self.addCleanup(patch.stopall)

    def test_missing_key(self):
        self.lose_key()
        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(REMOTE, {})
        self.assertIsNone(remote_has_follower(REMOTE, self.me))

    def test_changed_key(self):
        patch.dict(
            os.environ, {"NODE_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        ).start()
        self.addCleanup(patch.stopall)
        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(REMOTE, {})

    def test_friends_page_and_posting_survive(self):
        self.lose_key()
        Follow.objects.create(actor_fqid=self.me, object_fqid=REMOTE)
        Follow.objects.create(
            actor_fqid=REMOTE, object_fqid=self.me, state=Follow.ACCEPTED
        )
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("friends:list")).status_code, 200)
        entry = Entry.objects.create(author=self.user, title="t", content="c")
        self.assertEqual(deliver_entry_to_remote_inboxes(entry), [REMOTE])

    def test_admin_form_reports_missing_key(self):
        self.lose_key()
        form = NodeAdminForm({
            "url": "https://third.example.com",
            "username": "third",
            "password": "x",
            "outgoing_username": "us",
            "outgoing_password": "secret",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("outgoing_password", form.errors)


class OutgoingTests(WithKey):
    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_entry_carries_comments_and_likes(self, send):
        Follow.objects.create(
            actor_fqid=REMOTE, object_fqid=self.me, state=Follow.ACCEPTED
        )
        entry = Entry.objects.create(author=self.user, title="t", content="c")
        Like.objects.create(author=self.user, entry=entry)
        self.assertEqual(deliver_entry_to_remote_inboxes(entry), [])
        payload = send.call_args[0][1]
        self.assertEqual(payload["comments"]["count"], 0)
        self.assertEqual(payload["likes"]["count"], 1)
        self.assertEqual(len(payload["likes"]["src"]), 1)

    @patch("social.follow_pages.send_to_remote_inbox", return_value=201)
    def test_follow_accepts_the_profile_page_url(self, send):
        self.client.force_login(self.user)
        self.client.post(
            reverse("friends:follow_remote"),
            {"remote_url": f"{REMOTE_NODE}/authors/1/"},
        )
        self.assertEqual(send.call_args[0][0], REMOTE)
        self.assertTrue(
            Follow.objects.filter(actor_fqid=self.me, object_fqid=REMOTE).exists()
        )
