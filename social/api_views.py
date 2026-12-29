import base64
import binascii
import uuid
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from .node_sender import deliver_entry_to_remote_inboxes
from . import identity
from .access import can_open_entry, stream_entries_for
from .follow_views import clean_fqid
from .identity import author_serial
from .models import Entry, Comment, Like, RemoteInboxItem
from .serializers import (
    AuthorSerializer,
    EntrySerializer,
    CommentSerializer,
    LikeSerializer,
)


User = get_user_model()

# AI Assistance
# Gemini Generated code 2026-11-15
# Link to chat: https://gemini.google.com/share/d/1FcpVGb682VeRqU7Ptn-TpPREE7lwEowA?usp=sharing
class SocialPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "size"
    max_page_size = 100

    def get_page_number(self, request, paginator):
        raw_page = request.query_params.get(
            "page",
            request.query_params.get("page_number", 1),
        )
        try:
            page_num = int(raw_page)
            return page_num if page_num >= 1 else 1
        except (ValueError, TypeError):
            return 1

    def get_page_size(self, request):
        raw_size = request.query_params.get(self.page_size_query_param)
        if raw_size is None:
            return self.page_size
        try:
            size = int(raw_size)
            if size < 1:
                return self.page_size
            return min(size, self.max_page_size)
        except (ValueError, TypeError):
            return self.page_size

    def get_paginated_response(
        self,
        data,
        item_type="entries",
        items_key="items",
        extra=None,
    ):
        payload = {
            "type": item_type,
            "page_number": self.page.number,
            "size": self.get_page_size(self.request),
            "count": self.page.paginator.count,
            items_key: data,
        }
        if extra:
            payload.update(extra)
        return Response(payload, status=status.HTTP_200_OK)

    def paginate_response(
        self,
        queryset,
        request,
        serializer_class,
        view=None,
        item_type="entries",
        items_key="items",
        include_src=False,
        extra=None,
    ):
        page = self.paginate_queryset(queryset, request, view=view)
        serializer = serializer_class(page, many=True)
        merged_extra = dict(extra or {})
        if include_src:
            merged_extra["src"] = serializer.data
        return self.get_paginated_response(
            serializer.data,
            item_type=item_type,
            items_key=items_key,
            extra=merged_extra or None,
        )

# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
def _can_view_comment(user, comment):
    #a comment is visible to whoever can open its entry, and to its own author
    return can_open_entry(user, comment.entry) or (
        user.is_authenticated and comment.author_id == user.pk
    )


def _can_view_like(user, like):
    #a like is visible to whoever can open the entry it belongs to
    entry = like.entry or like.comment.entry
    return can_open_entry(user, entry)

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _normalize_fqid(raw_fqid):
    return unquote(raw_fqid).strip().rstrip("/")

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _extract_trailing_uuid(normalized_fqid):
    tail = normalized_fqid.rsplit("/",1)[-1]
    return uuid.UUID(tail)

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _resolve_author_by_fqid(author_fqid):
    normalized = _normalize_fqid(author_fqid)
    prefix = identity.author_fqid_from_serial("").rstrip("/") + "/"
    if not normalized.startswith(prefix):
        raise Http404("Author not found")
    serial = normalized[len(prefix):].strip("/")
    if not serial or "/" in serial:
        raise Http404("Author not found")
    return get_object_or_404(User, pk=serial)

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _resolve_entry_by_fqid(entry_fqid):
    normalized = _normalize_fqid(entry_fqid)
    entry = Entry.objects.select_related("author").filter(
        fqid__in=[normalized, f"{normalized}/"]
    ).first()
    if entry is None or entry.visibility == Entry.Visibility.DELETED:
        raise Http404("Entry not found")
    return entry

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _resolve_comment_by_fqid(comment_fqid):
    normalized = _normalize_fqid(comment_fqid)
    try:
        comment_uuid = _extract_trailing_uuid(normalized)
    except ValueError:
        raise Http404("Comment not found")

    comment = get_object_or_404(
        Comment.objects.select_related("author", "entry", "entry__author"),
        pk=comment_uuid,
    )
    base = settings.NODE_URL.rstrip("/")
    valid_urls = {
        f"{base}/api/authors/{author_serial(comment.entry.author)}/entries/{comment.entry.id}/comments/{comment.id}",
        f"{base}/api/authors/{author_serial(comment.author)}/commented/{comment.id}",
    }
    if normalized not in valid_urls:
        raise Http404("Comment not found")
    return comment

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _resolve_like_by_fqid(like_fqid):
    normalized = _normalize_fqid(like_fqid)
    try:
        like_uuid = _extract_trailing_uuid(normalized)
    except ValueError:
        raise Http404("Like not found")

    like = get_object_or_404(
        Like.objects.select_related(
            "author",
            "entry",
            "entry__author",
            "comment",
            "comment__entry",
            "comment__entry__author",
        ),
        pk=like_uuid,
    )
    expected = (
        f"{settings.NODE_URL.rstrip('/')}/api/authors/"
        f"{author_serial(like.author)}/liked/{like.id}"
    )
    if normalized != expected:
        raise Http404("Like not found")
    return like

# Public author profile API
class AuthorDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id):
        author = get_object_or_404(User, pk=author_serial_id)
        serializer = AuthorSerializer(author)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


# List and create entries
class AuthorEntryListAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id):
        author = get_object_or_404(User, pk=author_serial_id)

        entries = Entry.objects.filter(
            author=author,
            visibility=Entry.Visibility.PUBLIC,
        ).order_by("-published")

        # Pagination
        try:
            page_num = int(
                request.query_params.get(
                    "page",
                    request.query_params.get("page_number", 1),
                )
            )
            if page_num < 1:
                page_num = 1
        except (ValueError, TypeError):
            page_num = 1

        try:
            size = int(request.query_params.get("size", 10))
            if size < 1:
                size = 10
        except (ValueError, TypeError):
            size = 10

        total_count = entries.count()
        start = (page_num - 1) * size
        end = start + size

        serializer = EntrySerializer(
            entries[start:end],
            many=True,
        )

        return SocialPagination().paginate_response(
            entries,
            request,
            EntrySerializer,
            view=self,
            include_src=True,
        )


    def post(self, request, author_serial_id):
        if not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if author_serial(request.user) != str(author_serial_id):
            return Response(
                {"detail": "You cannot create entries for this author."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = EntrySerializer(data=request.data)

        if serializer.is_valid():
            entry = serializer.save(author=request.user)
            deliver_entry_to_remote_inboxes(entry)

            return Response(
                serializer.data,
                status=status.HTTP_201_CREATED,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )


# View, edit and delete a single entry
class AuthorEntryDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_object(self, author_serial_id, entry_id):
        entry = get_object_or_404(
            Entry.objects.select_related("author"),
            pk=entry_id,
        )

        if author_serial(entry.author) != str(author_serial_id):
            return None

        if entry.visibility == Entry.Visibility.DELETED:
            return None

        return entry

    def get(self, request, author_serial_id, entry_id):
        entry = self.get_object(author_serial_id, entry_id)

        if entry is None or not can_open_entry(request.user, entry):
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = EntrySerializer(entry)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, author_serial_id, entry_id):
        entry = self.get_object(author_serial_id, entry_id)

        if entry is None:
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not request.user.is_authenticated or entry.author != request.user:
            return Response(
                {"detail": "Forbidden."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = EntrySerializer(
            entry,
            data=request.data,
            partial=True,
        )

        if serializer.is_valid():
            entry = serializer.save(author=request.user)
            deliver_entry_to_remote_inboxes(entry)

            return Response(
                serializer.data,
                status=status.HTTP_200_OK,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, author_serial_id, entry_id):
        entry = self.get_object(author_serial_id, entry_id)

        if entry is None:
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not request.user.is_authenticated or entry.author != request.user:
            return Response(
                {"detail": "Forbidden."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Soft-delete: preserve the database record
        entry.visibility = Entry.Visibility.DELETED
        entry.save(update_fields=["visibility", "updated"])
        deliver_entry_to_remote_inboxes(entry)

        return Response(status=status.HTTP_204_NO_CONTENT)


# Serve images with visibility checks
class EntryImageAPIView(APIView):

    def get(self, request, author_serial_id, entry_id):
        entry = get_object_or_404(
            Entry.objects.select_related("author"),
            pk=entry_id,
        )

        if author_serial(entry.author) != str(author_serial_id):
            return HttpResponse(status=404)

        if entry.visibility == Entry.Visibility.DELETED:
            return HttpResponse(status=404)

        if not can_open_entry(request.user, entry):
            return HttpResponse(status=404)

        if entry.content_type not in [
            Entry.ContentType.PNG,
            Entry.ContentType.JPEG,
            Entry.ContentType.BASE64,
        ]:
            return HttpResponse(status=404)

        try:
            content = entry.content

            if "," in content:
                content = content.split(",", 1)[1]

            image_data = base64.b64decode(
                content,
                validate=True,
            )

            mime_type = entry.content_type.split(";")[0]

            if entry.content_type == Entry.ContentType.BASE64:
                mime_type = "application/octet-stream"

            return HttpResponse(
                image_data,
                content_type=mime_type,
            )

        except (binascii.Error, ValueError):
            return HttpResponse(status=400)


# Comments on an entry
class EntryCommentsView(APIView):

    def get_entry(self, author_serial_id, entry_id):
        entry = get_object_or_404(
            Entry.objects.select_related("author"),
            pk=entry_id,
        )

        if author_serial(entry.author) != str(author_serial_id):
            return None

        if entry.visibility == Entry.Visibility.DELETED:
            return None

        return entry

    def get(self, request, author_serial_id, entry_id):
        entry = self.get_entry(author_serial_id, entry_id)

        if entry is None:
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Restrict private comments to approved friends,
        # the entry author, and the comment's author.
        if not can_open_entry(request.user, entry):
            if entry.visibility != Entry.Visibility.FRIENDS:
                return Response(
                    {"detail": "Entry not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if not request.user.is_authenticated:
                return Response(
                    {"detail": "Entry not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            comments = Comment.objects.filter(
                entry=entry,
                author=request.user,
            )
        else:
            comments = Comment.objects.filter(entry=entry)

        serializer = CommentSerializer(comments, many=True)

        return Response(
            {
                "type": "comments",
                "page": request.build_absolute_uri(),
                "id": request.build_absolute_uri(),
                "comments": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, author_serial_id, entry_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "Authentication required."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        entry = self.get_entry(author_serial_id, entry_id)

        if entry is None:
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not can_open_entry(request.user, entry):
            return Response(
                {"error": "No access to comment."},
                status=status.HTTP_403_FORBIDDEN,
            )

        comment_text = (
            request.data.get("comment")
            or request.data.get("content")
        )

        if not isinstance(comment_text, str) or not comment_text.strip():
            return Response(
                {"error": "Comment text is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        content_type = (
            request.data.get("contentType")
            or request.data.get("content_type")
            or "text/markdown"
        )

        comment_obj = Comment.objects.create(
            entry=entry,
            author=request.user,
            content=comment_text,
            content_type=content_type,
        )

        serializer = CommentSerializer(comment_obj)

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
        )


# Likes on an entry
class EntryLikesView(APIView):

    def get_entry(self, author_serial_id, entry_id):
        entry = get_object_or_404(
            Entry.objects.select_related("author"),
            pk=entry_id,
        )

        if author_serial(entry.author) != str(author_serial_id):
            return None

        if entry.visibility == Entry.Visibility.DELETED:
            return None

        return entry

    def get(self, request, author_serial_id, entry_id):
        entry = self.get_entry(author_serial_id, entry_id)

        if entry is None or not can_open_entry(request.user, entry):
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        likes = Like.objects.filter(entry=entry)
        serializer = LikeSerializer(likes, many=True)

        return Response(
            {
                "type": "likes",
                "page": request.build_absolute_uri(),
                "id": request.build_absolute_uri(),
                "items": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, author_serial_id, entry_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "Authentication required."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        entry = self.get_entry(author_serial_id, entry_id)

        if entry is None:
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not can_open_entry(request.user, entry):
            return Response(
                {"error": "No access to like."},
                status=status.HTTP_403_FORBIDDEN,
            )

        like_obj, created = Like.objects.get_or_create(
            author=request.user,
            entry=entry,
            comment=None,
        )

        serializer = LikeSerializer(like_obj)

        return Response(
            serializer.data,
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )


# Likes on a comment
class CommentLikesView(APIView):

    def get_comment(self, author_serial_id, entry_id, comment_id):
        comment = get_object_or_404(
            Comment.objects.select_related(
                "entry",
                "entry__author",
            ),
            pk=comment_id,
            entry_id=entry_id,
        )

        if author_serial(comment.entry.author) != str(author_serial_id):
            return None

        if comment.entry.visibility == Entry.Visibility.DELETED:
            return None

        return comment

    def get(self, request, author_serial_id, entry_id, comment_id):
        comment = self.get_comment(
            author_serial_id,
            entry_id,
            comment_id,
        )

        if comment is None:
            return Response(
                {"detail": "Comment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not can_open_entry(request.user, comment.entry):
            return Response(
                {"detail": "Comment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        likes = Like.objects.filter(comment=comment)
        serializer = LikeSerializer(likes, many=True)

        return Response(
            {
                "type": "likes",
                "page": request.build_absolute_uri(),
                "id": request.build_absolute_uri(),
                "items": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, author_serial_id, entry_id, comment_id):
        if not request.user.is_authenticated:
            return Response(
                {"error": "Authentication required."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        comment = self.get_comment(
            author_serial_id,
            entry_id,
            comment_id,
        )

        if comment is None:
            return Response(
                {"detail": "Comment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not can_open_entry(request.user, comment.entry):
            return Response(
                {"error": "No access to like."},
                status=status.HTTP_403_FORBIDDEN,
            )

        like_obj, created = Like.objects.get_or_create(
            author=request.user,
            comment=comment,
            entry=None,
        )

        serializer = LikeSerializer(like_obj)

        return Response(
            serializer.data,
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class AuthorListAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request):
        authors = User.objects.all().order_by("pk")
        
        return SocialPagination().paginate_response(
            authors,
            request,
            AuthorSerializer,
            view=self,
            item_type="authors",
            items_key="authors",
        )

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class AuthorStreamAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id):
        author = get_object_or_404(User, pk=author_serial_id)

        if not request.user.is_authenticated or author_serial(request.user) != str(author_serial_id):
            return Response(
                {"detail": "Forbidden."},
                status=status.HTTP_403_FORBIDDEN,
            )

        entries = stream_entries_for(author)

        return SocialPagination().paginate_response(
            entries,
            request,
            EntrySerializer,
            view=self,
            include_src=True,
        )


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class AuthorCommentedListView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id=None, author_fqid=None):
        if author_fqid is not None:
            author = _resolve_author_by_fqid(author_fqid)
        else:
            author = get_object_or_404(User, pk=author_serial_id)

        comments = Comment.objects.filter(author=author).select_related(
            "author",
            "entry",
            "entry__author",
        ).order_by("-published")

        visible_comments = [
            c for c in comments if _can_view_comment(request.user, c)
        ]

        return SocialPagination().paginate_response(
            visible_comments,
            request,
            CommentSerializer,
            view=self,
            item_type="comments",
            items_key="comments",
            include_src=True,
            extra={
                "page": request.build_absolute_uri(),
                "id": request.build_absolute_uri(),
            },
        )

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class CommentDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id=None, comment_id=None, comment_fqid=None):
        if comment_fqid is not None:
            comment = _resolve_comment_by_fqid(comment_fqid)
        else:
            comment = get_object_or_404(
                Comment.objects.select_related("author", "entry", "entry__author"),
                pk=comment_id,
            )
            if author_serial(comment.author) != str(author_serial_id):
                return Response(
                    {"detail": "Comment not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        if not _can_view_comment(request.user, comment):
            return Response(
                {"detail": "Comment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = CommentSerializer(comment)
        return Response(serializer.data, status=status.HTTP_200_OK)


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class AuthorLikedListView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id=None, author_fqid=None):
        if author_fqid is not None:
            author = _resolve_author_by_fqid(author_fqid)
        else:
            author = get_object_or_404(User, pk=author_serial_id)

        likes = Like.objects.filter(author=author).select_related(
            "author",
            "entry",
            "entry__author",
            "comment",
            "comment__entry",
            "comment__entry__author",
        ).order_by("-published")

        visible_likes = [
            like for like in likes if _can_view_like(request.user, like)
        ]
        
        return SocialPagination().paginate_response(
            visible_likes,
            request,
            LikeSerializer,
            view=self,
            item_type="likes",
            items_key="items",
            include_src=True,
            extra={
                "page": request.build_absolute_uri(),
                "id": request.build_absolute_uri(),
            },
        )


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
# Retrieve a single like (by serial or global FQID) (#43, #45)
class LikeDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id=None, like_id=None, like_fqid=None):
        if like_fqid is not None:
            like = _resolve_like_by_fqid(like_fqid)
        else:
            like = get_object_or_404(
                Like.objects.select_related(
                    "author",
                    "entry",
                    "entry__author",
                    "comment",
                    "comment__entry",
                    "comment__entry__author",
                ),
                pk=like_id,
            )
            if author_serial(like.author) != str(author_serial_id):
                return Response(
                    {"detail": "Like not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        if not _can_view_like(request.user, like):
            return Response(
                {"detail": "Like not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = LikeSerializer(like)
        return Response(serializer.data, status=status.HTTP_200_OK)


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
# FQID entry wrappers delegating to existing serial views
class EntryFQIDDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return AuthorEntryDetailAPIView().get(request, author_serial(entry.author), entry.id)

    def put(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return AuthorEntryDetailAPIView().put(request, author_serial(entry.author), entry.id)

    def delete(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return AuthorEntryDetailAPIView().delete(request, author_serial(entry.author), entry.id)


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class EntryFQIDImageAPIView(APIView):
    def get(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return EntryImageAPIView().get(request, author_serial(entry.author), entry.id)


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class EntryFQIDCommentsView(APIView):
    def get(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return EntryCommentsView().get(request, author_serial(entry.author), entry.id)

    def post(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return EntryCommentsView().post(request, author_serial(entry.author), entry.id)


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
class EntryFQIDLikesView(APIView):
    def get(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return EntryLikesView().get(request, author_serial(entry.author), entry.id)

    def post(self, request, entry_fqid):
        entry = _resolve_entry_by_fqid(entry_fqid)
        return EntryLikesView().post(request, author_serial(entry.author), entry.id)

# AI Assistance
# Gemini generated code 2026-11-29
# Link to chat: https://gemini.google.com/share/d/1zNR2TOLbXWATAhGkU2Do6uZO8JF_R7oG?usp=sharing
class EntryCommentDetailAPIView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request, author_serial_id, entry_id, comment_fqid):
        author = get_object_or_404(User, pk=author_serial_id)

        entry = get_object_or_404(
            Entry.objects.select_related("author"),
            id=entry_id,
            author=author,
        )

        # Do not expose deleted entries or entries the viewer cannot access
        if entry.visibility == Entry.Visibility.DELETED or not can_open_entry(request.user, entry):
            return Response(
                {"detail": "Entry not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        target_fqid = clean_fqid(comment_fqid)

        # 1. Check remote comments delivered to this author's inbox for this entry
        remote_item = RemoteInboxItem.objects.filter(
            recipient=author,
            object_type="comment",
            object_fqid=target_fqid,
            sender_node__is_active=True,
        ).first()

        if remote_item is not None and isinstance(remote_item.payload, dict):
            payload_entry = str(remote_item.payload.get("entry", "")).rstrip("/")
            if entry.fqid and payload_entry == entry.fqid.rstrip("/"):
                return Response(remote_item.payload, status=status.HTTP_200_OK)

        # 2. Fallback: check local comments whose full URL ID matches target_fqid
        for comment in Comment.objects.filter(entry=entry).select_related("author"):
            serialized = CommentSerializer(comment, context={"request": request}).data
            if str(serialized.get("id", "")).rstrip("/") == target_fqid:
                return Response(serialized, status=status.HTTP_200_OK)

        return Response(
            {"detail": "Comment not found."},
            status=status.HTTP_404_NOT_FOUND,
        )
