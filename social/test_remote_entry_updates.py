
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from social.models import (
    Entry,
    Follow,
    RemoteEntryDelivery,
)
from social.node_sender import (
    NodeDeliveryError,
    deliver_entry_to_remote_inboxes,
)


User = get_user_model()


class RemoteEntryUpdateTests(TestCase):

    def setUp(self):
        self.author = User.objects.create_user(
            username="henil",
            password="test12345",
        )

        self.author_fqid = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{self.author.pk}"
        )

        self.ben_fqid = "https://ben.example.com/api/authors/1"
        self.andrej_fqid = "https://andrej.example.com/api/authors/5"

        self.entry = Entry.objects.create(
            author=self.author,
            title="Original Post",
            content="Original content",
            content_type=Entry.ContentType.PLAIN,
            visibility=Entry.Visibility.PUBLIC,
        )

    def follow(self, remote_fqid):
        return Follow.objects.create(
            actor_fqid=remote_fqid,
            object_fqid=self.author_fqid,
            state=Follow.ACCEPTED,
        )

    def delivery(self, remote_fqid):
        return RemoteEntryDelivery.objects.get(
            entry=self.entry,
            recipient_fqid=remote_fqid,
        )

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_new_post_delivered_to_follower(self, mocked_send):
        self.follow(self.ben_fqid)

        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.ben_fqid)
        self.assertEqual(payload["title"], "Original Post")
        self.assertEqual(payload["visibility"], "PUBLIC")
        self.assertTrue(
            self.delivery(self.ben_fqid).last_delivery_succeeded
        )

    @patch("social.node_sender.send_to_remote_inbox", return_value=200)
    def test_edited_post_resends_updated_content(self, mocked_send):
        self.follow(self.ben_fqid)
        deliver_entry_to_remote_inboxes(self.entry)

        self.entry.title = "Edited Post"
        self.entry.content = "Updated content"
        self.entry.save()

        mocked_send.reset_mock()
        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.ben_fqid)
        self.assertEqual(payload["title"], "Edited Post")
        self.assertEqual(payload["content"], "Updated content")
        self.assertEqual(payload["id"], self.entry.fqid)

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_edit_still_sent_after_unfollow(self, mocked_send):
        follow = self.follow(self.ben_fqid)
        deliver_entry_to_remote_inboxes(self.entry)

        follow.delete()

        self.entry.content = "Edited after unfollow"
        self.entry.save()

        mocked_send.reset_mock()
        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.ben_fqid)
        self.assertEqual(payload["content"], "Edited after unfollow")

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_delete_sent_after_unfollow(self, mocked_send):
        follow = self.follow(self.ben_fqid)
        deliver_entry_to_remote_inboxes(self.entry)

        follow.delete()

        self.entry.visibility = Entry.Visibility.DELETED
        self.entry.save()

        mocked_send.reset_mock()
        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.ben_fqid)
        self.assertEqual(payload["visibility"], "DELETED")
        self.assertEqual(payload["content"], "")
        self.assertEqual(payload["id"], self.entry.fqid)

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_same_recipient_not_sent_twice(self, mocked_send):
        self.follow(self.ben_fqid)
        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.reset_mock()
        deliver_entry_to_remote_inboxes(self.entry)

        self.assertEqual(mocked_send.call_count, 1)
        self.assertEqual(
            RemoteEntryDelivery.objects.filter(
                entry=self.entry,
                recipient_fqid=self.ben_fqid,
            ).count(),
            1,
        )

    @patch("social.node_sender.send_to_remote_inbox")
    def test_failed_delivery_is_recorded(self, mocked_send):
        self.follow(self.ben_fqid)

        mocked_send.side_effect = NodeDeliveryError("Offline")

        deliver_entry_to_remote_inboxes(self.entry)

        delivery = self.delivery(self.ben_fqid)

        self.assertFalse(delivery.last_delivery_succeeded)
        self.assertIn("Offline", delivery.last_error)

    @patch("social.node_sender.send_to_remote_inbox")
    def test_failed_node_does_not_block_other_node(self, mocked_send):
        self.follow(self.ben_fqid)
        self.follow(self.andrej_fqid)

        def send(recipient, payload):
            if recipient == self.ben_fqid:
                raise NodeDeliveryError("Ben offline")
            return 201

        mocked_send.side_effect = send

        deliver_entry_to_remote_inboxes(self.entry)

        self.assertEqual(mocked_send.call_count, 2)
        self.assertFalse(
            self.delivery(self.ben_fqid).last_delivery_succeeded
        )
        self.assertTrue(
            self.delivery(self.andrej_fqid).last_delivery_succeeded
        )

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_friends_only_revokes_former_recipient(self, mocked_send):
        self.follow(self.ben_fqid)

        # Ben initially receives a PUBLIC post.
        deliver_entry_to_remote_inboxes(self.entry)

        # Change it to FRIENDS, without a mutual follow.
        self.entry.visibility = Entry.Visibility.FRIENDS
        self.entry.save()

        mocked_send.reset_mock()
        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.assert_called_once()

        recipient, payload = mocked_send.call_args.args

        self.assertEqual(recipient, self.ben_fqid)
        self.assertEqual(payload["visibility"], "DELETED")
        self.assertEqual(payload["content"], "")

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_deleted_post_not_sent_to_new_followers(self, mocked_send):
        self.entry.visibility = Entry.Visibility.DELETED
        self.entry.save()

        self.follow(self.ben_fqid)

        deliver_entry_to_remote_inboxes(self.entry)

        mocked_send.assert_not_called()

    @patch("social.node_sender.send_to_remote_inbox", return_value=201)
    def test_multiple_previous_recipients_receive_deletion(self, mocked_send):
        ben_follow = self.follow(self.ben_fqid)
        andrej_follow = self.follow(self.andrej_fqid)

        deliver_entry_to_remote_inboxes(self.entry)

        ben_follow.delete()
        andrej_follow.delete()

        self.entry.visibility = Entry.Visibility.DELETED
        self.entry.save()

        mocked_send.reset_mock()
        deliver_entry_to_remote_inboxes(self.entry)

        recipients = {
            call.args[0]
            for call in mocked_send.call_args_list
        }

        self.assertEqual(
            recipients,
            {self.ben_fqid, self.andrej_fqid},
        )

        for call in mocked_send.call_args_list:
            self.assertEqual(
                call.args[1]["visibility"],
                "DELETED",
            )
