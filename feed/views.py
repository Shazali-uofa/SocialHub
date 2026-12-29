import base64
import binascii

from urllib.parse import urlsplit

from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
from django.http import Http404
from django.views.decorators.http import require_POST

from social.models import (
    Entry,
    RemoteInboxItem,
    RemotePostComment,
    RemotePostLike,
    RemoteCommentLike,
)

from social.access import viewer_context
from social.visibility import can_view_entry
from social.viewer_context import user_fqid
from social import follow_logic as fl
from social.serializers import AuthorSerializer
from social.node_sender import (
    send_to_remote_inbox,
    NodeDeliveryError,
    fetch_remote_comments,
    fetch_remote_like_count,
)
from social.content import render_remote_markdown


SUCCESS_CODES = (200, 201, 202, 204)


def remote_image_url(content_type, content):
    """Convert a validated remote Base64 image into a displayable URL."""

    allowed_types = (
        "image/png;base64",
        "image/jpeg;base64",
        "application/base64",
    )

    if content_type not in allowed_types:
        return None

    if not isinstance(content, str):
        return None

    # Limit remote images to roughly 5 MB.
    if len(content) > 7_000_000:
        return None

    try:
        image_bytes = base64.b64decode(
            content,
            validate=True,
        )

    except (binascii.Error, ValueError):
        return None

    if len(image_bytes) > 5 * 1024 * 1024:
        return None

    # Validate the actual image signature.
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        mime_type = "image/png"

    elif image_bytes.startswith(b"\xff\xd8\xff"):
        mime_type = "image/jpeg"

    else:
        return None

    if (
        content_type == "image/png;base64"
        and mime_type != "image/png"
    ):
        return None

    if (
        content_type == "image/jpeg;base64"
        and mime_type != "image/jpeg"
    ):
        return None

    return f"data:{mime_type};base64,{content}"


def normalize_fqid(value):
    """Normalize trailing slashes for URL comparisons."""

    if not isinstance(value, str):
        return ""

    return value.strip().rstrip("/")


def safe_text(value, default=""):
    """Return a valid string from a remote payload."""

    return value if isinstance(value, str) else default


def remote_author_name(author):
    """Extract a readable remote author name."""

    if not isinstance(author, dict):
        return "Remote Author"

    for field in ("displayName", "username", "name"):
        name = author.get(field)

        if isinstance(name, str) and name.strip():
            return name.strip()[:150]

    return "Remote Author"


def latest_remote_entries(user):
    """Return the latest known entries accessible to the viewer."""

    items = RemoteInboxItem.objects.filter(
        object_type="entry",
        sender_node__is_active=True,
    ).select_related(
        "sender_node"
    ).order_by("-received_at", "-pk")

    seen = set()

    for item in items:

        if not valid_remote_post(item):
            continue

        entry_id = normalize_fqid(item.object_fqid)

        if entry_id in seen:
            continue

        seen.add(entry_id)

        visibility = item.payload.get("visibility")

        # Never display deleted entries.
        if visibility == "DELETED":
            continue

        # Public entries are available to everyone.
        if visibility == "PUBLIC":
            yield item
            continue

        if not user.is_authenticated:
            continue

        # Private entries require delivery to this viewer.
        if visibility in ("FRIENDS", "UNLISTED"):

            recipient_has_entry = RemoteInboxItem.objects.filter(
                recipient=user,
                sender_node=item.sender_node,
                object_type="entry",
                object_fqid__in=[
                    entry_id,
                    entry_id + "/",
                ],
                payload__visibility=visibility,
            ).exists()

            if not recipient_has_entry:
                continue

            me = normalize_fqid(user_fqid(user))
            author_id = normalize_fqid(item.author_fqid)

            if visibility == "FRIENDS":

                if fl.are_friends(me, author_id):
                    yield item

            elif visibility == "UNLISTED":

                if fl.get_following(me).filter(
                    object_fqid=author_id
                ).exists():
                    yield item


def remote_post_accessible(user, item):
    """Check whether a user can access a remote post."""

    if not valid_remote_post(item):
        return False

    if not item.sender_node.is_active:
        return False

    visibility = item.payload.get("visibility")

    # Public posts are accessible to everyone.
    if visibility == "PUBLIC":
        return True

    # Private posts require authentication.
    if not user.is_authenticated:
        return False

    # Private inbox entries must belong to this user.
    if not RemoteInboxItem.objects.filter(
        recipient=user,
        sender_node=item.sender_node,
        object_type="entry",
        object_fqid__in=[
            normalize_fqid(item.object_fqid),
            normalize_fqid(item.object_fqid) + "/",
        ],
        payload__visibility=visibility,
    ).exists():
        return False

    me = normalize_fqid(user_fqid(user))
    author_id = normalize_fqid(item.author_fqid)

    # Unlisted posts appear for accepted followers.
    if visibility == "UNLISTED":

        return fl.get_following(me).filter(
            object_fqid=author_id,
        ).exists()

    # Friends-only posts require mutual follows.
    if visibility == "FRIENDS":
        return fl.are_friends(me, author_id)

    # Deleted and unsupported posts remain hidden.
    return False


def valid_remote_post(item):
    """Validate remote entry identity and structure."""

    payload = item.payload

    if not isinstance(payload, dict):
        return False

    object_type = payload.get("type")

    if (
        not isinstance(object_type, str)
        or object_type.lower() != "entry"
    ):
        return False

    author = payload.get("author")

    if not isinstance(author, dict):
        return False

    author_id = normalize_fqid(author.get("id"))
    entry_id = normalize_fqid(payload.get("id"))

    if not author_id or not entry_id:
        return False

    if author_id != normalize_fqid(item.author_fqid):
        return False

    if entry_id != normalize_fqid(item.object_fqid):
        return False

    return True


def remote_content_html(content_type, content):
    """Render remote CommonMark using the existing sanitizer."""

    if content_type != "text/markdown":
        return ""

    if not isinstance(content, str):
        return ""

    return render_remote_markdown(content)


def remote_published_date(item):
    """Return the remote publication time when valid."""

    published = item.payload.get("published")
    published_at = None

    if isinstance(published, str):

        try:
            published_at = parse_datetime(published)

        except (ValueError, TypeError, OverflowError):
            published_at = None

    # Fall back to the time our node received the post.
    if published_at is None:
        published_at = item.received_at

    if timezone.is_naive(published_at):
        published_at = timezone.make_aware(published_at)

    return published_at


def get_accessible_remote_post(request, item_id):
    """Retrieve the latest accessible version of a remote post."""

    item = get_object_or_404(
        RemoteInboxItem.objects.select_related("sender_node"),
        pk=item_id,
        object_type="entry",
        sender_node__is_active=True,
    )

    if not valid_remote_post(item):
        raise Http404("Invalid remote post")

    entry_id = normalize_fqid(item.object_fqid)

    # Find the latest known version of this entry.
    latest_item = next(
        (
            candidate
            for candidate in latest_remote_entries(request.user)
            if normalize_fqid(candidate.object_fqid) == entry_id
        ),
        None,
    )

    if latest_item is None:
        raise Http404("Post unavailable")

    if not remote_post_accessible(request.user, latest_item):
        raise Http404("Post unavailable")

    return latest_item


def stream(request):
    """Display accessible local and remote entries."""

    filter_mode = request.GET.get("filter", "all")

    if filter_mode not in ("all", "following", "friends"):
        filter_mode = "all"

    # Retrieve local entries, excluding deleted posts.
    entries = Entry.objects.exclude(
        visibility=Entry.Visibility.DELETED
    ).select_related(
        "author"
    ).order_by("-published")

    viewer = viewer_context(request.user)

    visible_entries = [
        entry
        for entry in entries
        if can_view_entry(
            author_id=entry.author_id,
            visibility=entry.visibility,
            viewer=viewer,
            via_direct_link=False,
        )
    ]

    # Following filter for local entries.
    if filter_mode in ("following", "friends"):

        visible_entries = [
            entry
            for entry in visible_entries
            if viewer.follows(entry.author_id)
        ]

    feed_items = [
        {
            "is_remote": False,
            "entry": entry,
            "sort_date": entry.published,
        }
        for entry in visible_entries
    ]

    # Remote inbox entries belong to authenticated users.
    if request.user.is_authenticated:

        me = normalize_fqid(user_fqid(request.user))

        # Retrieve all known remote entries.
        remote_items = latest_remote_entries(request.user)

        # Retrieve accepted remote following relationships.
        following = {
            normalize_fqid(fqid)
            for fqid in fl.get_following(me).values_list(
                "object_fqid",
                flat=True,
            )
        }

        seen = set()

        for item in remote_items:

            if not valid_remote_post(item):
                continue

            payload = item.payload
            author_data = payload["author"]

            author_id = normalize_fqid(item.author_fqid)
            entry_id = normalize_fqid(item.object_fqid)

            # Avoid displaying duplicate remote entries.
            if entry_id in seen:
                continue

            seen.add(entry_id)

            # Enforce visibility rules.
            if not remote_post_accessible(request.user, item):
                continue

            # Following tab only shows accepted follows.
            if (
                filter_mode in ("following", "friends")
                and author_id not in following
            ):
                continue

            title = safe_text(
                payload.get("title"),
                "Remote Post",
            )

            description = safe_text(
                payload.get("description")
            )

            content = safe_text(
                payload.get("content")
            )

            content_type = safe_text(
                payload.get("contentType"),
                "text/plain",
            )

            published_at = remote_published_date(item)

            feed_items.append({
                "is_remote": True,
                "remote_item_id": item.pk,
                "author_name": remote_author_name(author_data),
                "author_fqid": author_id,
                "title": title,
                "description": description,
                "content": content,
                "content_type": content_type,

                # Render CommonMark securely.
                "rendered_content": remote_content_html(
                    content_type,
                    content,
                ),

                "image_url": remote_image_url(
                    content_type,
                    content,
                ),

                "visibility": payload.get("visibility"),
                "published": published_at,
                "sort_date": published_at,
            })

    # Combine local and remote entries, newest first.
    feed_items.sort(
        key=lambda post: post["sort_date"],
        reverse=True,
    )

    return render(
        request,
        "feed/stream.html",
        {
            "feed_items": feed_items,
            "filter_mode": filter_mode,
        },
    )


# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
def get_remote_like_count(item):
    """Likes a remote entry has: asked from its node, else what it sent us."""

    #same rule as comments: no node-wide credentials for friends-only entries
    if item.payload.get("visibility") in ("PUBLIC", "UNLISTED"):
        count = fetch_remote_like_count(item.payload["id"])

        if count is not None:
            return count

    likes = item.payload.get("likes")

    if isinstance(likes, dict):
        count = likes.get("count")

        if isinstance(count, int) and count >= 0:
            return count

        if isinstance(likes.get("src"), list):
            return len(likes["src"])

    return None


def get_remote_comments(item):
    """Retrieve and validate comments belonging to a remote entry."""

    # Do not retrieve comments using node-wide credentials
    # for friends-only entries until private access is supported.
    if item.payload.get("visibility") not in (
        "PUBLIC",
        "UNLISTED",
    ):
        return []

    entry_id = normalize_fqid(item.payload["id"])

    comments = fetch_remote_comments(
        item.payload["id"]
    )

    # Use embedded comments when retrieval is unavailable.
    if not comments:

        embedded = item.payload.get("comments", {})

        if isinstance(embedded, dict):
            comments = embedded.get("src", [])

    if not isinstance(comments, list):
        return []

    result = []
    seen = set()

    for comment in comments:

        if not isinstance(comment, dict):
            continue

        if comment.get("type") != "comment":
            continue

        author = comment.get("author")

        if not isinstance(author, dict):
            continue

        comment_id = normalize_fqid(
            comment.get("id")
        )

        author_id = normalize_fqid(
            author.get("id")
        )

        comment_entry = normalize_fqid(
            comment.get("entry")
        )

        if (
            not comment_id
            or not author_id
            or len(comment_id) > 500
            or comment_entry != entry_id
            or comment_id in seen
            or not isinstance(comment.get("comment"), str)
        ):
            continue

        # Validate the comment author's URL and comment ID.
        try:

            parsed = urlsplit(author_id)

            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or not parsed.path.startswith("/api/authors/")
                or len(parsed.path.split("/")) != 4
            ):
                continue

            prefix = f"{author_id}/commented/"

            if not comment_id.startswith(prefix):
                continue

            serial = comment_id[len(prefix):]

            if (
                not serial
                or any(c in serial for c in "/?#")
            ):
                continue

        except ValueError:
            continue

        seen.add(comment_id)

        result.append(dict(comment))

    return result


@login_required
def remote_detail(request, item_id):
    """Display a remote entry and its interactions."""

    item = get_accessible_remote_post(
        request,
        item_id,
    )

    payload = item.payload
    author = payload["author"]

    visibility = payload.get("visibility")

    content = safe_text(payload.get("content"))

    content_type = safe_text(
        payload.get("contentType"),
        "text/plain",
    )

    # Public and unlisted entries may have shareable links.
    share_url = None

    # Support remote nodes using either web or page.
    for web_url in (
        payload.get("web"),
        payload.get("page"),
    ):

        if (
            visibility not in ("PUBLIC", "UNLISTED")
            or not isinstance(web_url, str)
        ):
            continue

        try:

            parsed = urlsplit(web_url)
            node_url = urlsplit(item.sender_node.url)

            # Only accept links belonging to the sending node.
            if (
                parsed.scheme == "https"
                and parsed.netloc == node_url.netloc
                and parsed.hostname
                and not parsed.username
                and not parsed.password
                and parsed.path.startswith("/")
            ):
                share_url = web_url
                break

        except ValueError:
            continue

    post = {
        "remote_item_id": item.pk,

        "title": safe_text(
            payload.get("title"),
            "Remote Post",
        ),

        "share_url": share_url,

        "description": safe_text(
            payload.get("description")
        ),

        "content": content,
        "content_type": content_type,

        # Render remote Markdown in the detail page.
        "rendered_content": remote_content_html(
            content_type,
            content,
        ),

        "visibility": visibility,
        "author_name": remote_author_name(author),
        "published": remote_published_date(item),

        "image_url": remote_image_url(
            content_type,
            content,
        ),
    }

    # Retrieve comments written locally by the current user.
    comments = RemotePostComment.objects.filter(
        remote_post=item,
        author=request.user,
    ).select_related(
        "author"
    ).order_by("-published")

    # Retrieve comments from the remote node.
    remote_comments = get_remote_comments(item)

    # Retrieve previously delivered comment likes.
    liked_comment_ids = set(
        RemoteCommentLike.objects.filter(
            author=request.user,
            delivered=True,
        ).values_list(
            "comment_fqid",
            flat=True,
        )
    )

    local_prefix = settings.NODE_URL.rstrip("/") + "/"

    my_author_fqid = normalize_fqid(
        user_fqid(request.user)
    )

    # Prevent displaying our own comments twice.
    local_comment_ids = {
        f"{my_author_fqid}/commented/{comment.id}"
        for comment in comments
    }

    remote_comments = [
        comment
        for comment in remote_comments
        if normalize_fqid(comment["id"])
        not in local_comment_ids
    ]

    for comment in remote_comments:

        comment_id = normalize_fqid(
            comment["id"]
        )

        comment_author_id = normalize_fqid(
            comment["author"]["id"]
        )

        comment["liked"] = (
            comment_id in liked_comment_ids
        )

        comment["can_like"] = (
            not comment_author_id.startswith(local_prefix)
        )

        comment["author_name"] = remote_author_name(
            comment["author"]
        )

    # Only show a successful post like as delivered.
    liked = RemotePostLike.objects.filter(
        remote_post=item,
        author=request.user,
        delivered=True,
    ).exists()

    return render(
        request,
        "feed/remote_detail.html",
        {
            "post": post,
            "comments": comments,
            "remote_comments": remote_comments,
            "liked": liked,
            "like_count": get_remote_like_count(item),
        },
    )


@login_required
@require_POST
def remote_like(request, item_id):
    """Send a like to an accessible remote entry."""

    item = get_accessible_remote_post(
        request,
        item_id,
    )

    payload = item.payload

    # Reuse an existing like to prevent duplicates.
    like, created = RemotePostLike.objects.get_or_create(
        author=request.user,
        remote_post=item,
    )

    if like.delivered:

        messages.info(
            request,
            "You already liked this post.",
        )

        return redirect(
            "remote_detail",
            item_id=item.pk,
        )

    my_author_fqid = normalize_fqid(
        user_fqid(request.user)
    )

    my_author = dict(
        AuthorSerializer(request.user).data
    )

    # Preserve our canonical author identity.
    my_author["id"] = my_author_fqid

    like_payload = {
        "type": "like",

        "id": f"{my_author_fqid}/liked/{like.id}",

        "summary": (
            f"{request.user.username} likes your entry"
        ),

        "author": my_author,

        # Preserve the remote node's original entry ID.
        "object": payload["id"],

        "published": like.published.isoformat(),
    }

    try:

        status_code = send_to_remote_inbox(
            item.author_fqid,
            like_payload,
        )

        if status_code not in SUCCESS_CODES:

            raise NodeDeliveryError(
                f"Remote node returned HTTP {status_code}."
            )

    except (NodeDeliveryError, OSError, ValueError):

        # Keep the local record so delivery can be retried.
        messages.error(
            request,
            "Like saved locally, but delivery failed. "
            "Please try again.",
        )

    else:

        like.delivered = True

        like.save(
            update_fields=["delivered"],
        )

        messages.success(
            request,
            "Post liked successfully!",
        )

    return redirect(
        "remote_detail",
        item_id=item.pk,
    )


@login_required
@require_POST
def remote_comment(request, item_id):
    """Send a comment to an accessible remote entry."""

    item = get_accessible_remote_post(
        request,
        item_id,
    )

    payload = item.payload

    content = request.POST.get(
        "comment",
        "",
    ).strip()

    # Validate comment length.
    if not content or len(content) > 5000:

        messages.error(
            request,
            "Comment must contain between 1 and 5000 characters.",
        )

        return redirect(
            "remote_detail",
            item_id=item.pk,
        )

    # Save locally with a stable comment ID.
    comment = RemotePostComment.objects.create(
        author=request.user,
        remote_post=item,
        content=content,
    )

    my_author_fqid = normalize_fqid(
        user_fqid(request.user)
    )

    my_author = dict(
        AuthorSerializer(request.user).data
    )

    my_author["id"] = my_author_fqid

    comment_payload = {
        "type": "comment",

        "id": f"{my_author_fqid}/commented/{comment.id}",

        "author": my_author,
        "comment": comment.content,
        "contentType": "text/plain",

        # Preserve the remote entry's original ID.
        "entry": payload["id"],

        "published": comment.published.isoformat(),
    }

    try:

        status_code = send_to_remote_inbox(
            item.author_fqid,
            comment_payload,
        )

        if status_code not in SUCCESS_CODES:

            raise NodeDeliveryError(
                f"Remote node returned HTTP {status_code}."
            )

    except (NodeDeliveryError, OSError, ValueError):

        messages.error(
            request,
            "Comment saved locally, but delivery failed.",
        )

    else:

        comment.delivered = True

        comment.save(
            update_fields=["delivered"],
        )

        messages.success(
            request,
            "Comment sent successfully!",
        )

    return redirect(
        "remote_detail",
        item_id=item.pk,
    )


@login_required
@require_POST
def remote_comment_like(request, item_id):
    """Send a like for a verified remote comment."""

    # Check that the user can access the remote entry.
    item = get_accessible_remote_post(
        request,
        item_id,
    )

    comment_id = normalize_fqid(
        request.POST.get("comment_id", "")
    )

    if not comment_id:
        raise Http404("Invalid comment ID.")

    # Verify that the requested comment belongs to this entry.
    comment = next(
        (
            candidate
            for candidate in get_remote_comments(item)
            if normalize_fqid(candidate["id"]) == comment_id
        ),
        None,
    )

    if comment is None:
        raise Http404("Comment not found.")

    recipient = normalize_fqid(
        comment["author"]["id"]
    )

    local_prefix = settings.NODE_URL.rstrip("/") + "/"

    # This endpoint handles remote comment authors.
    if recipient.startswith(local_prefix):

        messages.error(
            request,
            "This comment belongs to a local author.",
        )

        return redirect(
            "remote_detail",
            item_id=item.pk,
        )

    # Prevent duplicate comment likes.
    like, created = RemoteCommentLike.objects.get_or_create(
        author=request.user,
        comment_fqid=comment_id,
    )

    if like.delivered:

        messages.info(
            request,
            "You already liked this comment.",
        )

        return redirect(
            "remote_detail",
            item_id=item.pk,
        )

    # Generate the local author's information.
    my_author_fqid = normalize_fqid(
        user_fqid(request.user)
    )

    my_author = dict(
        AuthorSerializer(request.user).data
    )

    my_author["id"] = my_author_fqid

    # A comment like references the comment, not the entry.
    like_payload = {
        "type": "like",

        "id": f"{my_author_fqid}/liked/{like.id}",

        "author": my_author,

        "summary": (
            f"{request.user.username} likes your comment"
        ),

        "object": comment["id"],

        "published": like.published.isoformat(),
    }

    try:

        # Send the like to the remote comment author's inbox.
        status_code = send_to_remote_inbox(
            recipient,
            like_payload,
        )

        if status_code not in SUCCESS_CODES:

            raise NodeDeliveryError(
                f"Remote node returned HTTP {status_code}."
            )

    except (NodeDeliveryError, OSError, ValueError):

        # Keep the record so delivery can be retried.
        messages.error(
            request,
            "Could not deliver the comment like. "
            "Please try again.",
        )

    else:

        like.delivered = True

        like.save(
            update_fields=["delivered"],
        )

        messages.success(
            request,
            "Comment like sent successfully!",
        )

    return redirect(
        "remote_detail",
        item_id=item.pk,
    )
