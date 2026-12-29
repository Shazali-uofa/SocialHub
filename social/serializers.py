
import base64
import binascii

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import serializers

from . import identity
from .identity import author_serial
from .models import (
    Entry,
    Comment,
    Like,
    EDITABLE_VISIBILITIES,
    IMAGE_CONTENT_TYPES,
)


User = get_user_model()


# Convert author information into API responses
class AuthorSerializer(serializers.ModelSerializer):
    type = serializers.CharField(default="author", read_only=True)
    id = serializers.SerializerMethodField()
    host = serializers.SerializerMethodField()
    displayName = serializers.SerializerMethodField()
    web = serializers.SerializerMethodField()
    page = serializers.SerializerMethodField()
    github = serializers.SerializerMethodField()
    profileImage = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "type",
            "id",
            "host",
            "displayName",
            "web",
            "page",
            "github",
            "profileImage",
            "description",
        ]

    def get_id(self, obj):
        return identity.author_api_url(obj)

    def get_host(self, obj):
        return f"{settings.NODE_URL.rstrip('/')}/api/"

    def get_web(self, obj):
        return identity.author_web_url(obj)

    def get_page(self, obj):
        return self.get_web(obj)

    def get_displayName(self, obj):
        profile = getattr(obj, "profile", None)

        if profile and profile.display_name:
            return profile.display_name

        return obj.username

    def get_github(self, obj):
        profile = getattr(obj, "profile", None)
        return profile.github if profile else getattr(obj, "github", "")

    def get_profileImage(self, obj):
        profile = getattr(obj, "profile", None)
        return (
            profile.profile_image
            if profile
            else getattr(obj, "profile_image", "")
        )

    def get_description(self, obj):
        profile = getattr(obj, "profile", None)
        return profile.description if profile else ""


# Convert entries into API responses
class EntrySerializer(serializers.ModelSerializer):
    type = serializers.CharField(default="entry", read_only=True)
    id = serializers.CharField(source="fqid", read_only=True)
    web = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)

    contentType = serializers.ChoiceField(
        choices=Entry.ContentType.choices,
        source="content_type",
    )

    visibility = serializers.ChoiceField(
        choices=EDITABLE_VISIBILITIES,
        default=Entry.Visibility.PUBLIC.value,
    )

    class Meta:
        model = Entry
        fields = [
            "type",
            "title",
            "id",
            "web",
            "description",
            "contentType",
            "content",
            "author",
            "published",
            "visibility",
        ]

        read_only_fields = ["published"]

        extra_kwargs = {
            "content": {"trim_whitespace": False},
        }

    def get_web(self, obj):
        return identity.entry_web_url(obj)

    def validate_content(self, value):
        if not value.strip():
            raise serializers.ValidationError(
                "This field may not be blank."
            )

        return value

    def validate(self, attrs):
        # Preserve existing values during partial updates
        existing = self.instance

        content_type = attrs.get(
            "content_type",
            existing.content_type if existing else Entry.ContentType.PLAIN,
        )

        body = attrs.get(
            "content",
            existing.content if existing else "",
        )

        # Validate Base64 image content
        if content_type in IMAGE_CONTENT_TYPES:
            try:
                base64.b64decode(body, validate=True)
            except (binascii.Error, ValueError):
                raise serializers.ValidationError({
                    "content": "Invalid base64 image data."
                })

        return attrs


# Convert comments into API responses
class CommentSerializer(serializers.ModelSerializer):
    type = serializers.CharField(default="comment", read_only=True)
    author = AuthorSerializer(read_only=True)

    comment = serializers.CharField(
        source="content",
    )

    contentType = serializers.CharField(
        source="content_type",
        read_only=True,
    )

    id = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "type",
            "author",
            "comment",
            "contentType",
            "published",
            "id",
        ]

    def get_id(self, obj):
        return (
            f"{settings.NODE_URL.rstrip('/')}/api/authors/"
            f"{author_serial(obj.entry.author)}/entries/"
            f"{obj.entry.id}/comments/{obj.id}"
        )

# AI Assistance
# Gemini Bugfixing 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
# Convert entry/comment Likes into API responses
class LikeSerializer(serializers.ModelSerializer):
    type = serializers.CharField(default="like", read_only=True)
    id = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)
    summary = serializers.SerializerMethodField()
    object = serializers.SerializerMethodField()

    class Meta:
        model = Like
        fields = [
            "type",
            "id",
            "summary",
            "author",
            "object",
            "published",
        ]

    def get_summary(self, obj):
        name = obj.author.username
        target_type = "entry" if obj.entry else "comment"

        return f"{name} likes your {target_type}"

    def get_object(self, obj):
        if obj.entry:
            return obj.entry.fqid

        if obj.comment:
            return (
                f"{obj.comment.entry.fqid}/comments/"
                f"{obj.comment.id}"
            )

    def get_id(self, obj):
        return(
                f"{settings.NODE_URL.rstrip('/')}/api/authors/"
                f"{author_serial(obj.author)}/liked/{obj.id}"
        )

        return ""
