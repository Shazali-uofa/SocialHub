
import os
from unittest.mock import patch, MagicMock

from cryptography.fernet import Fernet
from django.test import TestCase

from .models import Node
from .node_crypto import encrypt_password
from .node_sender import send_to_remote_inbox, NodeDeliveryError

from urllib.error import HTTPError, URLError
from io import BytesIO
class NodeSenderTests(TestCase):

    def setUp(self):
        # Use a test encryption key, not your real key.
        self.key = Fernet.generate_key().decode()
        self.key_patch = patch.dict(
            os.environ,
            {"NODE_ENCRYPTION_KEY": self.key},
        )
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)

        self.remote_author = (
            "https://remote.example.com/api/authors/123"
        )

        self.node = Node.objects.create(
            url="https://remote.example.com",
            username="incoming_user",
            password_hash="unused-for-this-test",
            outgoing_username="outgoing_user",
            outgoing_password_encrypted=encrypt_password("secret123"),
            is_active=True,
        )

        self.payload = {
            "type": "follow",
            "actor": {
                "id": "https://my-node.example.com/api/authors/1"
            },
            "object": {"id": self.remote_author},
        }

    @patch("social.node_sender.build_opener")
    def test_successful_delivery(self, mock_build_opener):
        mock_response = MagicMock()
        mock_response.status = 201

        mock_build_opener.return_value.open.return_value.__enter__.return_value = (
            mock_response
        )

        result = send_to_remote_inbox(
            self.remote_author,
            self.payload,
        )

        self.assertEqual(result, 201)
        mock_build_opener.assert_called_once()

        request = mock_build_opener.return_value.open.call_args.args[0]

        self.assertEqual(
            request.full_url,
            self.remote_author + "/inbox",
        )
        self.assertEqual(request.get_method(), "POST")
        self.assertTrue(
            request.get_header("Authorization").startswith("Basic ")
        )

    @patch("social.node_sender.build_opener")
    def test_disabled_node(self, mock_build_opener):
        self.node.is_active = False
        self.node.save()

        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(self.remote_author, self.payload)

        mock_build_opener.assert_not_called()

    @patch("social.node_sender.build_opener")
    def test_unknown_node(self, mock_build_opener):
        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(
                "https://unknown.example.com/api/authors/123",
                self.payload,
            )

        mock_build_opener.assert_not_called()

    @patch("social.node_sender.build_opener")
    def test_missing_outgoing_credentials(self, mock_build_opener):
        self.node.outgoing_username = ""
        self.node.save()

        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(self.remote_author, self.payload)

        mock_build_opener.assert_not_called()


    @patch("social.node_sender.build_opener")
    def test_inbox_trailing_slash_fallback(self, mock_build_opener):
        mock_response = MagicMock()
        mock_response.status = 201

        success = MagicMock()
        success.__enter__.return_value = mock_response

        opener = mock_build_opener.return_value

        opener.open.side_effect = [
            HTTPError(
                self.remote_author + "/inbox",
                404,
                "Not Found",
                {},
                BytesIO(b""),
            ),
            success,
        ]

        result = send_to_remote_inbox(
            self.remote_author,
            self.payload,
        )

        self.assertEqual(result, 201)
        self.assertEqual(opener.open.call_count, 2)

        first_request = opener.open.call_args_list[0].args[0]
        second_request = opener.open.call_args_list[1].args[0]

        self.assertEqual(
            first_request.full_url,
            self.remote_author + "/inbox",
        )

        self.assertEqual(
            second_request.full_url,
            self.remote_author + "/inbox/",
        )

        # Both requests must preserve the original payload.
        self.assertEqual(
            first_request.data,
            second_request.data,
        )

    @patch("social.node_sender.build_opener")
    def test_inbox_method_not_allowed_fallback(
        self,
        mock_build_opener,
    ):
        mock_response = MagicMock()
        mock_response.status = 201

        success = MagicMock()
        success.__enter__.return_value = mock_response

        opener = mock_build_opener.return_value

        opener.open.side_effect = [
            HTTPError(
                self.remote_author + "/inbox",
                405,
                "Method Not Allowed",
                {},
                BytesIO(b""),
            ),
            success,
        ]

        result = send_to_remote_inbox(
            self.remote_author,
            self.payload,
        )

        self.assertEqual(result, 201)
        self.assertEqual(opener.open.call_count, 2)

    @patch("social.node_sender.build_opener")
    def test_unauthorized_request_not_retried(
        self,
        mock_build_opener,
    ):
        opener = mock_build_opener.return_value

        opener.open.side_effect = HTTPError(
            self.remote_author + "/inbox",
            401,
            "Unauthorized",
            {},
            BytesIO(b""),
        )

        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(
                self.remote_author,
                self.payload,
            )

        opener.open.assert_called_once()

    @patch("social.node_sender.build_opener")
    def test_network_failure_not_retried(
        self,
        mock_build_opener,
    ):
        opener = mock_build_opener.return_value

        opener.open.side_effect = URLError("Offline")

        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(
                self.remote_author,
                self.payload,
            )

        opener.open.assert_called_once()

    @patch("social.node_sender.build_opener")
    def test_cross_node_redirect_rejected(
        self,
        mock_build_opener,
    ):
        opener = mock_build_opener.return_value

        opener.open.side_effect = HTTPError(
            self.remote_author + "/inbox",
            302,
            "Found",
            {
                "Location": "https://untrusted.example.com/inbox/"
            },
            BytesIO(b""),
        )

        with self.assertRaises(NodeDeliveryError):
            send_to_remote_inbox(
                self.remote_author,
                self.payload,
            )

        opener.open.assert_called_once()

    @patch("social.node_sender.build_opener")
    def test_same_node_inbox_redirect_fallback(
        self,
        mock_build_opener,
    ):
        mock_response = MagicMock()
        mock_response.status = 201

        success = MagicMock()
        success.__enter__.return_value = mock_response

        opener = mock_build_opener.return_value

        opener.open.side_effect = [
            HTTPError(
                self.remote_author + "/inbox",
                307,
                "Temporary Redirect",
                {
                    "Location": self.remote_author + "/inbox/"
                },
                BytesIO(b""),
            ),
            success,
        ]

        result = send_to_remote_inbox(
            self.remote_author,
            self.payload,
        )

        self.assertEqual(result, 201)
        self.assertEqual(opener.open.call_count, 2)