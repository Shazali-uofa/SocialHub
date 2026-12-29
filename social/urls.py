
from django.urls import path

from . import views, api_views, profile_views


app_name = "social"

urlpatterns = [
    # Create a new entry
    path(
        "entries/new/",
        views.entry_create,
        name="create",
    ),

    # View an entry in the browser
    path(
        "authors/<str:author_serial>/entries/<uuid:entry_id>",
        views.entry_detail,
        name="detail",
    ),

    # My profile
    path(
        "profile/",
        profile_views.profile,
        name="profile",
    ),

    # Author profiles
    path(
        "authors/<str:author_serial>/",
        views.author_profile,
        name="author_profile",
    ),
    path(
        "authors/<str:author_serial>/edit/",
        views.author_profile_edit,
        name="author_profile_edit",
    ),

    # Author API
    path(
        "api/authors/<str:author_serial_id>/",
        api_views.AuthorDetailAPIView.as_view(),
        name="api_author_detail",
    ),
    # AI Assistance
    # Gemini Generation 2026-11-14
    # Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
    # Authors list API
    path(
        "api/authors/",
        api_views.AuthorListAPIView.as_view(),
        name="api_author_list",
    ),

    # AI Assistance
    # Gemini Generation 2026-11-14
    # Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
    # Author stream API
    path(
        "api/authors/<str:author_serial_id>/stream",
        api_views.AuthorStreamAPIView.as_view(),
        name="api_author_stream",
    ),

    # Entry list and creation API
    path(
        "api/authors/<str:author_serial_id>/entries/",
        api_views.AuthorEntryListAPIView.as_view(),
        name="api_entry_list",
    ),

    # Entry image API
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>/image",
        api_views.EntryImageAPIView.as_view(),
        name="api_entry_image",
    ),

    # Single entry API
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>",
        api_views.AuthorEntryDetailAPIView.as_view(),
        name="api_entry_detail",
    ),

    # Comments API
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>/comments",
        api_views.EntryCommentsView.as_view(),
        name="api_entry_comments",
    ),
    # AI Assistance
    # Gemini Generated Code 2026-11-29
    # Link to chat: https://gemini.google.com/share/d/1UZ_c5OhL9TQaR-bQBlzAv3LZNU9s2eCt?usp=sharing
    # Commented APIs
    path(
        "api/authors/<str:author_serial_id>/commented",
        api_views.AuthorCommentedListView.as_view(),
        name="api_author_commented",
    ),
    path(
        "api/authors/<str:author_serial_id>/commented/<uuid:comment_id>",
        api_views.CommentDetailAPIView.as_view(),
        name="api_author_commented_detail",
    ),
    path(
        "api/authors/<path:author_fqid>/commented",
        api_views.AuthorCommentedListView.as_view(),
        name="api_author_fqid_commented",
    ),
    path(
        "api/commented/<path:comment_fqid>",
        api_views.CommentDetailAPIView.as_view(),
        name="api_comment_fqid_detail",
    ),
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>/comments",
        api_views.EntryCommentsView.as_view(),
        name="api_entry_comments",
    ),
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>/comments/<path:comment_fqid>",
        api_views.EntryCommentDetailAPIView.as_view(),
        name="api_entry_comment_detail",
    ),

    # Entry Likes API
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>/likes",
        api_views.EntryLikesView.as_view(),
        name="api_entry_likes",
    ),

    # AI Assistance
    # Gemini Generation 2026-11-14
    # Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
    # Liked APIs
    path(
        "api/authors/<str:author_serial_id>/liked",
        api_views.AuthorLikedListView.as_view(),
        name="api_author_liked",
    ),
    path(
        "api/authors/<str:author_serial_id>/liked/<uuid:like_id>",
        api_views.LikeDetailAPIView.as_view(),
        name="api_author_liked_detail",
    ),
    path(
        "api/authors/<path:author_fqid>/liked",
        api_views.AuthorLikedListView.as_view(),
        name="api_author_fqid_liked",
    ),
    path(
        "api/liked/<path:like_fqid>",
        api_views.LikeDetailAPIView.as_view(),
        name="api_like_fqid_detail",
    ),

    # Comment Likes API
    path(
        "api/authors/<str:author_serial_id>/entries/<uuid:entry_id>/comments/<uuid:comment_id>/likes",
        api_views.CommentLikesView.as_view(),
        name="api_comment_likes",
    ),

    # Public stream API
    path(
        "api/posts/public",
        views.PublicStreamView.as_view(),
        name="public-stream",
    ),

    # Like a post through the website
    path(
        "authors/<str:author_serial>/entries/<uuid:entry_id>/like/",
        views.entry_like,
        name="entry_like",
    ),

    # Comment on a post through the website
    path(
        "authors/<str:author_serial>/entries/<uuid:entry_id>/comment/",
        views.entry_comment,
        name="entry_comment",
    ),

        # Edit an existing post
    path(
        "authors/<str:author_serial>/entries/<uuid:entry_id>/edit/",
        views.entry_edit,
        name="entry_edit",
    ),

    # Delete an existing post
    path(
        "authors/<str:author_serial>/entries/<uuid:entry_id>/delete/",
        views.entry_delete,
        name="entry_delete",
    ),

    # List an author's entries (used after deleting)
    path(
        "authors/<str:author_serial>/entries/",
        views.author_entry_list,
        name="author_entries",
    ),

    # AI Assistance
    # Gemini Generation 2026-11-14
    # Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
    # Entries by full FQID (subpaths MUST appear before base <path:entry_fqid>)
    path(
        "api/entries/<path:entry_fqid>/image",
        api_views.EntryFQIDImageAPIView.as_view(),
        name="api_entry_fqid_image",
    ),
    path(
        "api/entries/<path:entry_fqid>/comments",
        api_views.EntryFQIDCommentsView.as_view(),
        name="api_entry_fqid_comments",
    ),
    path(
        "api/entries/<path:entry_fqid>/likes",
        api_views.EntryFQIDLikesView.as_view(),
        name="api_entry_fqid_likes",
    ),
    path(
        "api/entries/<path:entry_fqid>",
        api_views.EntryFQIDDetailAPIView.as_view(),
        name="api_entry_fqid_detail",
    ),

    path(
    "authors/<str:author_serial>/entries/<uuid:entry_id>/comments/<uuid:comment_id>/like/",
    views.comment_like,
    name="comment_like",
),
]
