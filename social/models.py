
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


# Follow relationships between authors
class Follow(models.Model):
    REQUESTING = "requesting"
    ACCEPTED = "accepted"
    REJECTED = "rejected"

    STATE_CHOICES = [
        (REQUESTING, "Requesting"),
        (ACCEPTED, "Accepted"),
        (REJECTED, "Rejected"),
    ]

    actor_fqid = models.URLField(max_length=500)
    object_fqid = models.URLField(max_length=500)

    state = models.CharField(
        max_length=10,
        choices=STATE_CHOICES,
        default=REQUESTING,
    )

    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor_fqid", "object_fqid"],
                name="unique_follow",
            ),
        ]

    def __str__(self):
        return (
            f"{self.actor_fqid} -> "
            f"{self.object_fqid} ({self.state})"
        )


# Posts created by authors
class Entry(models.Model):

    class ContentType(models.TextChoices):
        PLAIN = "text/plain", "Plain Text"
        MARKDOWN = "text/markdown", "CommonMark"
        PNG = "image/png;base64", "PNG Image"
        JPEG = "image/jpeg;base64", "JPEG Image"
        BASE64 = "application/base64", "Base64 File"

    class Visibility(models.TextChoices):
        PUBLIC = "PUBLIC", "Public"
        FRIENDS = "FRIENDS", "Friends"
        UNLISTED = "UNLISTED", "Unlisted"
        DELETED = "DELETED", "Deleted"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="entries",
    )

    title = models.CharField(max_length=200)

    description = models.TextField(
        blank=True,
        default="",
    )

    content = models.TextField()

    content_type = models.CharField(
        max_length=40,
        choices=ContentType.choices,
        default=ContentType.PLAIN,
    )

    visibility = models.CharField(
        max_length=16,
        choices=Visibility.choices,
        default=Visibility.PUBLIC,
    )

    published = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(auto_now=True)

    fqid = models.URLField(
        max_length=500,
        unique=True,
        null=True,
        blank=True,
    )

    # GitHub activity integration
    github_event_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
    )

    def save(self, *args, **kwargs):
        if not self.fqid:
            self.fqid = (
                f"{settings.NODE_URL.rstrip('/')}/api/authors/"
                f"{self.author.pk}/entries/{self.id}"
            )

        super().save(*args, **kwargs)

    @property
    def is_image(self):
        return self.content_type in IMAGE_CONTENT_TYPES

    class Meta:
        ordering = ["-published"]


# Allowed visibility values for creating and editing
EDITABLE_VISIBILITIES = [
    (
        Entry.Visibility.PUBLIC.value,
        Entry.Visibility.PUBLIC.label,
    ),
    (
        Entry.Visibility.UNLISTED.value,
        Entry.Visibility.UNLISTED.label,
    ),
    (
        Entry.Visibility.FRIENDS.value,
        Entry.Visibility.FRIENDS.label,
    ),
]


# Supported image content types
IMAGE_CONTENT_TYPES = [
    Entry.ContentType.PNG,
    Entry.ContentType.JPEG,
    Entry.ContentType.BASE64,
]


# Additional author profile information
class AuthorProfile(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )

    display_name = models.CharField(
        max_length=150,
        blank=True,
        default="",
    )

    description = models.TextField(
        blank=True,
        default="",
    )

    profile_image = models.URLField(
        max_length=500,
        blank=True,
        default="",
    )

    github = models.URLField(
        max_length=255,
        blank=True,
        default="",
    )

    def get_display_name(self):
        return self.display_name.strip() or self.user.username

    def __str__(self):
        return self.get_display_name()


# Automatically create profiles for new users
@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_or_save_user_profile(sender, instance, created, **kwargs):
    if created:
        AuthorProfile.objects.get_or_create(
            user=instance,
            defaults={
                "display_name": instance.username,
            },
        )


# Comments on entries
class Comment(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    entry = models.ForeignKey(
        Entry,
        on_delete=models.CASCADE,
        related_name="comments",
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comments",
    )

    content = models.TextField()

    content_type = models.CharField(
        max_length=30,
        default="text/markdown",
    )

    published = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published"]

    def __str__(self):
        return (
            f"Comment by {self.author} "
            f"on {self.entry.id}"
        )


# Likes on entries or comments
class Like(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="likes",
    )

    entry = models.ForeignKey(
        Entry,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="likes",
    )

    comment = models.ForeignKey(
        Comment,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="likes",
    )

    published = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-published"]

        unique_together = [
            ("author", "entry"),
            ("author", "comment"),
        ]

    def clean(self):
        # A Like must belong to either an Entry or Comment
        if not self.entry and not self.comment:
            raise ValidationError(
                "Like must target an Entry or Comment."
            )

        # Prevent a Like targeting both
        if self.entry and self.comment:
            raise ValidationError(
                "Like cannot target both an Entry and Comment."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        if self.entry:
            target = f"Entry {self.entry.id}"
        else:
            target = f"Comment {self.comment.id}"

        return f"Like by {self.author} on {target}"


# Remote SocialHub servers
class Node(models.Model):
    url = models.URLField(max_length=500, unique=True)
    username = models.CharField(max_length=150)
    password_hash = models.CharField(max_length=128)
    is_active = models.BooleanField(default=True)

    # Credentials for connecting to remote nodes
    outgoing_username = models.CharField(
        max_length=150,
        blank=True,
    )
    outgoing_password_encrypted = models.TextField(
        blank=True,
    )

    #a node is not a local user: views treat it as anonymous unless they
    #check isinstance(request.user, Node)
    is_authenticated = False
    is_anonymous = True

    def __str__(self):
        return self.url


class RemoteInboxItem(models.Model):
    """Stores objects received from remote nodes."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="remote_inbox_items",
    )

    #removing a node also removes what it sent us (stop sharing)
    sender_node = models.ForeignKey(
        Node,
        on_delete=models.CASCADE,
    )

    object_fqid = models.URLField(max_length=500)
    author_fqid = models.URLField(max_length=500)
    object_type = models.CharField(max_length=20)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "object_fqid"],
                name="unique_remote_inbox_item",
            )
        ]


# Likes made by local users on remote posts
class RemotePostLike(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    remote_post = models.ForeignKey(
        RemoteInboxItem,
        on_delete=models.CASCADE,
        related_name="local_likes",
    )

    published = models.DateTimeField(
        default=timezone.now,
    )

    delivered = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["author", "remote_post"],
                name="unique_remote_post_like",
            )
        ]


# Comments made by local users on remote posts
class RemotePostComment(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    remote_post = models.ForeignKey(
        RemoteInboxItem,
        on_delete=models.CASCADE,
        related_name="local_comments",
    )

    content = models.TextField()

    published = models.DateTimeField(
        default=timezone.now,
    )

    delivered = models.BooleanField(default=False)


class RemoteEntryDelivery(models.Model):
    """Remember remote authors a post was sent to."""

    entry = models.ForeignKey(
        Entry,
        on_delete=models.CASCADE,
        related_name="remote_deliveries",
    )

    recipient_fqid = models.URLField(max_length=500)

    last_delivery_succeeded = models.BooleanField(
        default=False
    )

    last_error = models.TextField(
        blank=True,
        default="",
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["entry", "recipient_fqid"],
                name="unique_remote_entry_delivery",
            )
        ]


class RemoteCommentLike(models.Model):
    """Likes made by local users on remote comments."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    comment_fqid = models.URLField(max_length=500)

    published = models.DateTimeField(
        default=timezone.now,
    )

    delivered = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["author", "comment_fqid"],
                name="unique_remote_comment_like",
            )
        ]