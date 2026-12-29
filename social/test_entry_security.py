
import base64

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from social.identity import author_api_url
from social.models import Entry, Follow


class EntryAPIVisibilityTests(TestCase):

    def setUp(self):
        User = get_user_model()

        # Create three authors
        self.alice = User.objects.create_user(
            username="alice_security",
            password="TestPassword123!",
        )

        self.bob = User.objects.create_user(
            username="bob_security",
            password="TestPassword123!",
        )

        self.charlie = User.objects.create_user(
            username="charlie_security",
            password="TestPassword123!",
        )

        # Create entries with different visibility
        self.public_entry = self.create_entry(
            "Public Post",
            Entry.Visibility.PUBLIC,
        )

        self.unlisted_entry = self.create_entry(
            "Unlisted Post",
            Entry.Visibility.UNLISTED,
        )

        self.friends_entry = self.create_entry(
            "Friends Only Post",
            Entry.Visibility.FRIENDS,
        )

        self.deleted_entry = self.create_entry(
            "Deleted Post",
            Entry.Visibility.DELETED,
        )

    # Helper: Create a post
    def create_entry(self, title, visibility, content_type=None):
        return Entry.objects.create(
            author=self.alice,
            title=title,
            content="Test content",
            content_type=content_type or Entry.ContentType.PLAIN,
            visibility=visibility,
        )

    # Helper: Get entry API URL
    def entry_url(self, entry):
        return reverse(
            "social:api_entry_detail",
            kwargs={
                "author_serial_id": self.alice.pk,
                "entry_id": entry.pk,
            },
        )

    # Helper: Get image API URL
    def image_url(self, entry):
        return reverse(
            "social:api_entry_image",
            kwargs={
                "author_serial_id": self.alice.pk,
                "entry_id": entry.pk,
            },
        )

    # Helper: Create an image post
    def create_image(self, visibility):
        image_content = base64.b64encode(
            b"test-image-data"
        ).decode("ascii")

        return Entry.objects.create(
            author=self.alice,
            title="Test Image",
            content=image_content,
            content_type=Entry.ContentType.PNG,
            visibility=visibility,
        )

    # Helper: Create an approved follow relationship
    def follow(self, follower, target):
        Follow.objects.create(
            actor_fqid=author_api_url(follower),
            object_fqid=author_api_url(target),
            state=Follow.ACCEPTED,
        )

    # Helper: Make Alice and Bob mutual friends
    def make_friends(self):
        self.follow(self.bob, self.alice)
        self.follow(self.alice, self.bob)

    # TEST 1: Everyone can view public posts
    def test_anonymous_can_view_public_entry(self):
        response = self.client.get(
            self.entry_url(self.public_entry)
        )

        self.assertEqual(response.status_code, 200)

    # TEST 2: Anyone with the link can view unlisted posts
    def test_anonymous_can_view_unlisted_entry(self):
        response = self.client.get(
            self.entry_url(self.unlisted_entry)
        )

        self.assertEqual(response.status_code, 200)

    # TEST 3: Author can view their own Friends-only post
    def test_author_can_view_own_friends_entry(self):
        self.client.force_login(self.alice)

        response = self.client.get(
            self.entry_url(self.friends_entry)
        )

        self.assertEqual(response.status_code, 200)

    # TEST 4: Strangers cannot view Friends-only posts
    def test_stranger_cannot_view_friends_entry(self):
        self.client.force_login(self.charlie)

        response = self.client.get(
            self.entry_url(self.friends_entry)
        )

        self.assertEqual(response.status_code, 404)

    # TEST 5: Anonymous users cannot view Friends-only posts
    def test_anonymous_cannot_view_friends_entry(self):
        response = self.client.get(
            self.entry_url(self.friends_entry)
        )

        self.assertEqual(response.status_code, 404)

    # TEST 6: Mutual friends can view Friends-only posts
    def test_mutual_friend_can_view_friends_entry(self):
        self.make_friends()
        self.client.force_login(self.bob)

        response = self.client.get(
            self.entry_url(self.friends_entry)
        )

        self.assertEqual(response.status_code, 200)

    # TEST 7: One-way followers cannot view Friends-only posts
    def test_one_way_follower_cannot_view_friends_entry(self):
        self.follow(self.bob, self.alice)
        self.client.force_login(self.bob)

        response = self.client.get(
            self.entry_url(self.friends_entry)
        )

        self.assertEqual(response.status_code, 404)

    # TEST 8: Deleted posts cannot be opened by normal users
    def test_deleted_entry_not_accessible(self):
        self.client.force_login(self.alice)

        response = self.client.get(
            self.entry_url(self.deleted_entry)
        )

        self.assertEqual(response.status_code, 404)

    # TEST 9: Strangers cannot view Friends-only images
    def test_stranger_cannot_view_friends_image(self):
        image = self.create_image(Entry.Visibility.FRIENDS)
        self.client.force_login(self.charlie)

        response = self.client.get(
            self.image_url(image)
        )

        self.assertEqual(response.status_code, 404)

    # TEST 10: Friends can view Friends-only images
    def test_friend_can_view_friends_image(self):
        self.make_friends()

        image = self.create_image(Entry.Visibility.FRIENDS)
        self.client.force_login(self.bob)

        response = self.client.get(
            self.image_url(image)
        )

        self.assertEqual(response.status_code, 200)

    # TEST 11: Public images are available to everyone
    def test_public_image_accessible(self):
        image = self.create_image(Entry.Visibility.PUBLIC)

        response = self.client.get(
            self.image_url(image)
        )

        self.assertEqual(response.status_code, 200)

    # TEST 12: Deleted images cannot be accessed
    def test_deleted_image_not_accessible(self):
        image = self.create_image(Entry.Visibility.DELETED)

        response = self.client.get(
            self.image_url(image)
        )

        self.assertEqual(response.status_code, 404)

    # TEST 13: Another author cannot edit someone else's post
    def test_other_author_cannot_edit_entry(self):
        self.client.force_login(self.bob)

        response = self.client.put(
            self.entry_url(self.public_entry),
            data='{"title": "Hacked Title"}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)

        self.public_entry.refresh_from_db()
        self.assertEqual(self.public_entry.title, "Public Post")

    # TEST 14: Another author cannot delete someone else's post
    def test_other_author_cannot_delete_entry(self):
        self.client.force_login(self.bob)

        response = self.client.delete(
            self.entry_url(self.public_entry)
        )

        self.assertEqual(response.status_code, 403)

        self.public_entry.refresh_from_db()

        self.assertEqual(
            self.public_entry.visibility,
            Entry.Visibility.PUBLIC,
        )
