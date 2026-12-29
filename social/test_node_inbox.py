
import base64

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Node, Follow, RemoteInboxItem


class NodeInboxTests(TestCase):

    def setUp(self):
        self.client = APIClient()

        User = get_user_model()
        self.author = User.objects.create_user(
            username="alice",
            password="testpass123",
        )

        self.node = Node.objects.create(
            url="https://remote.example.com",
            username="remote_node",
            password_hash=make_password("secret123"),
            is_active=True,
        )

        self.inbox_url = f"/api/authors/{self.author.pk}/inbox"
        self.remote_author = (
            "https://remote.example.com/api/authors/123"
        )
        self.local_author = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{self.author.pk}"
        )

    def authenticate_node(self, password="secret123"):
        credentials = base64.b64encode(
            f"remote_node:{password}".encode()
        ).decode()

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Basic {credentials}"
        )

    def post_object(self, data):
        return self.client.post(
            self.inbox_url,
            data,
            format="json",
        )

    def follow_data(self):
        return {
            "type": "follow",
            "actor": {"id": self.remote_author},
            "object": {"id": self.local_author},
        }

    def entry_data(self):
        return {
            "type": "entry",
            "id": f"{self.remote_author}/entries/456",
            "author": {"id": self.remote_author},
            "title": "Hello from another node",
            "contentType": "text/plain",
            "content": "Hello!",
            "visibility": "PUBLIC",
        }

    def like_data(self):
        return {
            "type": "like",
            "id": f"{self.remote_author}/liked/789",
            "author": {"id": self.remote_author},
            "object": f"{self.local_author}/entries/111",
        }

    def comment_data(self):
        return {
            "type": "comment",
            "id": f"{self.remote_author}/commented/789",
            "author": {"id": self.remote_author},
            "comment": "Nice post!",
            "entry": f"{self.local_author}/entries/111",
        }

    # ---------- Authentication tests ----------

    def test_missing_credentials(self):
        response = self.post_object(self.follow_data())
        self.assertEqual(response.status_code, 401)

    def test_wrong_password(self):
        self.authenticate_node("wrong")
        response = self.post_object(self.follow_data())
        self.assertEqual(response.status_code, 401)

    def test_valid_node_credentials(self):
        self.authenticate_node()
        response = self.post_object(self.follow_data())
        self.assertEqual(response.status_code, 201)

    def test_disabled_node(self):
        self.node.is_active = False
        self.node.save()

        self.authenticate_node()
        response = self.post_object(self.follow_data())
        self.assertEqual(response.status_code, 401)

    # ---------- Follow tests ----------

    def test_remote_follow_saved(self):
        self.authenticate_node()

        response = self.post_object(self.follow_data())

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            Follow.objects.filter(
                actor_fqid=self.remote_author,
                object_fqid=self.local_author,
            ).exists()
        )

    def test_duplicate_follow(self):
        self.authenticate_node()

        self.post_object(self.follow_data())
        response = self.post_object(self.follow_data())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Follow.objects.filter(
                actor_fqid=self.remote_author,
                object_fqid=self.local_author,
            ).count(),
            1,
        )

    def test_follow_wrong_target(self):
        self.authenticate_node()

        data = self.follow_data()
        data["object"]["id"] = (
            "https://wrong.example.com/api/authors/999"
        )

        response = self.post_object(data)
        self.assertEqual(response.status_code, 400)

    def test_follow_impersonation(self):
        self.authenticate_node()

        data = self.follow_data()
        data["actor"]["id"] = (
            "https://another.example.com/api/authors/123"
        )

        response = self.post_object(data)
        self.assertEqual(response.status_code, 403)

    # ---------- Entry tests ----------

    def test_remote_entry_saved(self):
        self.authenticate_node()

        response = self.post_object(self.entry_data())

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            RemoteInboxItem.objects.filter(
                recipient=self.author,
                object_fqid=self.entry_data()["id"],
            ).exists()
        )

    def test_remote_entry_updated(self):
        self.authenticate_node()

        self.post_object(self.entry_data())

        data = self.entry_data()
        data["content"] = "Updated content!"

        response = self.post_object(data)

        self.assertEqual(response.status_code, 200)

        item = RemoteInboxItem.objects.get(
            object_fqid=data["id"]
        )
        self.assertEqual(
            item.payload["content"],
            "Updated content!",
        )

    def test_remote_entry_deleted(self):
        self.authenticate_node()

        self.post_object(self.entry_data())

        data = self.entry_data()
        data["visibility"] = "DELETED"

        response = self.post_object(data)

        self.assertEqual(response.status_code, 200)

        item = RemoteInboxItem.objects.get(
            object_fqid=data["id"]
        )
        self.assertEqual(
            item.payload["visibility"],
            "DELETED",
        )

    # ---------- Like tests ----------

    def test_remote_like_saved(self):
        self.authenticate_node()

        response = self.post_object(self.like_data())

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            RemoteInboxItem.objects.filter(
                object_fqid=self.like_data()["id"],
                object_type="like",
            ).exists()
        )

    def test_invalid_like(self):
        self.authenticate_node()

        data = self.like_data()
        del data["object"]

        response = self.post_object(data)

        self.assertEqual(response.status_code, 400)

    # ---------- Comment tests ----------

    def test_remote_comment_saved(self):
        self.authenticate_node()

        response = self.post_object(self.comment_data())

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            RemoteInboxItem.objects.filter(
                object_fqid=self.comment_data()["id"],
                object_type="comment",
            ).exists()
        )

    def test_invalid_comment(self):
        self.authenticate_node()

        data = self.comment_data()
        del data["comment"]

        response = self.post_object(data)

        self.assertEqual(response.status_code, 400)

    # ---------- General validation ----------

    def test_unsupported_object_type(self):
        self.authenticate_node()

        response = self.post_object(
            {"type": "unknown"}
        )

        self.assertEqual(response.status_code, 400)
