from django.test import TestCase
from django.contrib.auth import get_user_model
from social.models import Entry
from django.utils import timezone
from datetime import timedelta
from social.models import Follow
from django.conf import settings
class FeedTests(TestCase):
    
    # Public posts — Check that everyone can see public posts.
    def test_public_post_visible(self):
        # Create a test author
        User = get_user_model()
        user = User.objects.create_user(
            username="testuser",
            password="TestPassword123!"
        )

        # Create a public post
        Entry.objects.create(
            author=user,
            title="Hello World",
            content="My first post",
            visibility=Entry.Visibility.PUBLIC
        )

        # Request the news feed
        response = self.client.get("/feed/")

        # Check that the post appears
        self.assertContains(response, "Hello World")

    # Deleted posts — Check that deleted posts don't appear.
    def test_deleted_post_hidden(self):
        # Create a test author
        User = get_user_model()
        user = User.objects.create_user(
            username="deleteduser",
            password="TestPassword123!"
        )

        # Create a deleted post
        Entry.objects.create(
            author=user,
            title="Deleted Post",
            content="This should not appear",
            visibility=Entry.Visibility.DELETED
        )

        # Open the feed
        response = self.client.get("/feed/")

        # Check that the deleted post is NOT displayed
        self.assertNotContains(response, "Deleted Post")
    # Newest first — Check that newer posts appear above older ones.
    def test_newest_posts_first(self):
        # Create a test author
        User = get_user_model()
        user = User.objects.create_user(
            username="sortuser",
            password="TestPassword123!"
        )

        # Create an older post
        Entry.objects.create(
            author=user,
            title="Old Post",
            content="Older content",
            visibility=Entry.Visibility.PUBLIC,
            published=timezone.now() - timedelta(days=2)
        )

        # Create a newer post
        Entry.objects.create(
            author=user,
            title="New Post",
            content="Newer content",
            visibility=Entry.Visibility.PUBLIC,
            published=timezone.now()
        )

        # Open the feed
        response = self.client.get("/feed/")

        # Check that the newer post appears before the older one
        self.assertContains(response, "New Post")
        self.assertContains(response, "Old Post")
        self.assertLess(
            response.content.index(b"New Post"),
            response.content.index(b"Old Post")
        )

    # Edited posts — Check that updated content appears instead of old content.
    def test_edited_post_shows_latest_version(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="edituser",
            password="TestPassword123!"
        )

        # Create the original post
        entry = Entry.objects.create(
            author=user,
            title="Original Title",
            content="Original content",
            visibility=Entry.Visibility.PUBLIC
        )

        # Edit the existing post
        entry.title = "Updated Title"
        entry.content = "Updated content"
        entry.save()

        # Open the feed
        response = self.client.get("/feed/")

        # Confirm the latest version appears
        self.assertContains(response, "Updated Title")
        self.assertContains(response, "Updated content")
        self.assertNotContains(response, "Original Title")
        self.assertNotContains(response, "Original content")


    def test_follower_can_see_unlisted_post(self):
        User = get_user_model()

        # Create two users
        alex = User.objects.create_user(username="alex", password="TestPassword123!")
        john = User.objects.create_user(username="john", password="TestPassword123!")

        # Create an unlisted post by John
        Entry.objects.create(
            author=john,
            title="John Unlisted Post",
            content="Only followers should see this in their feed",
            visibility=Entry.Visibility.UNLISTED
        )

        # Match the author URLs used by Django's test client
        base_url = settings.NODE_URL.rstrip("/")

        alex_fqid = f"{base_url}/api/authors/{alex.pk}"
        john_fqid = f"{base_url}/api/authors/{john.pk}"

        # Alex follows John (accepted)
        Follow.objects.create(
            actor_fqid=alex_fqid,
            object_fqid=john_fqid,
            state=Follow.ACCEPTED
        )

        # Log in as Alex
        self.client.force_login(alex)

        # Alex opens the feed
        response = self.client.get("/feed/")

        # Alex should see John's unlisted post
        self.assertContains(response, "John Unlisted Post")

    def test_non_follower_cannot_see_unlisted_post(self):
        User = get_user_model()

        # Create two users
        alex = User.objects.create_user(
            username="alex", password="TestPassword123!"
        )
        john = User.objects.create_user(
            username="john", password="TestPassword123!"
        )

        # John creates an unlisted post
        Entry.objects.create(
            author=john,
            title="John Private Update",
            content="Unlisted content",
            visibility=Entry.Visibility.UNLISTED
        )

        # Alex is NOT following John
        self.client.force_login(alex)

        # Alex opens his feed
        response = self.client.get("/feed/")

        # John's unlisted post should NOT appear
        self.assertNotContains(response, "John Private Update")


    def test_friends_can_see_friends_only_post(self):
        User = get_user_model()

        # Create two users
        alex = User.objects.create_user(username="alex", password="TestPassword123!")
        john = User.objects.create_user(username="john", password="TestPassword123!")

        # John creates a friends-only post
        Entry.objects.create(
            author=john,
            title="Friends Only Post",
            content="Hello friends!",
            visibility=Entry.Visibility.FRIENDS
        )

        # Create their author URLs
        base = settings.NODE_URL.rstrip("/")
        alex_fqid = f"{base}/api/authors/{alex.pk}"
        john_fqid = f"{base}/api/authors/{john.pk}"

        # Both users follow each other
        Follow.objects.create(
            actor_fqid=alex_fqid,
            object_fqid=john_fqid,
            state=Follow.ACCEPTED
        )

        Follow.objects.create(
            actor_fqid=john_fqid,
            object_fqid=alex_fqid,
            state=Follow.ACCEPTED
        )

        # Alex opens his feed
        self.client.force_login(alex)
        response = self.client.get("/feed/")

        # Alex should see John's post
        self.assertContains(response, "Friends Only Post")


    def test_one_way_follower_cannot_see_friends_post(self):
        User = get_user_model()

        # Create two users
        alex = User.objects.create_user(
            username="alex", password="TestPassword123!"
        )
        john = User.objects.create_user(
            username="john", password="TestPassword123!"
        )

        # John creates a friends-only post
        Entry.objects.create(
            author=john,
            title="Secret Friends Post",
            content="Only mutual friends can see this",
            visibility=Entry.Visibility.FRIENDS
        )

        # Alex follows John, but John does not follow Alex
        base = settings.NODE_URL.rstrip("/")

        Follow.objects.create(
            actor_fqid=f"{base}/api/authors/{alex.pk}",
            object_fqid=f"{base}/api/authors/{john.pk}",
            state=Follow.ACCEPTED
        )

        # Alex opens his feed
        self.client.force_login(alex)
        response = self.client.get("/feed/")

        # Friends-only post must stay hidden
        self.assertNotContains(response, "Secret Friends Post")


    def test_pending_follower_cannot_see_unlisted_post(self):
        User = get_user_model()

        # Create two users
        alex = User.objects.create_user(username="alex", password="TestPassword123!")
        john = User.objects.create_user(username="john", password="TestPassword123!")

        # John creates an unlisted post
        Entry.objects.create(
            author=john,
            title="Pending Secret Post",
            content="Only accepted followers can see this",
            visibility=Entry.Visibility.UNLISTED
        )

        # Alex's follow request is still pending
        base = settings.NODE_URL.rstrip("/")

        Follow.objects.create(
            actor_fqid=f"{base}/api/authors/{alex.pk}",
            object_fqid=f"{base}/api/authors/{john.pk}",
            state=Follow.REQUESTING
        )

        # Alex opens the feed
        self.client.force_login(alex)
        response = self.client.get("/feed/")

        # The post must remain hidden
        self.assertNotContains(response, "Pending Secret Post")


    def test_author_can_see_own_restricted_posts(self):
        User = get_user_model()

        # Create Alex
        alex = User.objects.create_user(
            username="alex",
            password="TestPassword123!"
        )

        # Alex creates an UNLISTED post
        Entry.objects.create(
            author=alex,
            title="My Unlisted Post",
            content="My private update",
            visibility=Entry.Visibility.UNLISTED
        )

        # Alex creates a FRIENDS-only post
        Entry.objects.create(
            author=alex,
            title="My Friends Post",
            content="Hello friends",
            visibility=Entry.Visibility.FRIENDS
        )

        # Log in as Alex
        self.client.force_login(alex)

        # Open the news feed
        response = self.client.get("/feed/")

        # Both posts should appear
        self.assertContains(response, "My Unlisted Post")
        self.assertContains(response, "My Friends Post")