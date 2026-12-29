
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.safestring import mark_safe

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import identity
from .access import can_open_entry, visible_entries_for
from .forms import EntryForm, AuthorProfileForm
from .github_sync import sync_github_activity
from .models import Entry, AuthorProfile
from django.views.decorators.http import require_POST
from .models import Comment, Like
from .node_sender import deliver_entry_to_remote_inboxes
from .models import RemoteInboxItem

User = get_user_model()

ENTRIES_PER_PAGE = 20


# Redirect to a post's detail page
def _to_detail(entry):
    return redirect(
        "social:detail",
        author_serial=identity.author_serial(entry.author),
        entry_id=entry.id,
    )


# Find an entry and check whether the viewer can access it
def _entry_or_404(request, author_serial, entry_id):
    entry = Entry.objects.select_related("author").filter(
        pk=entry_id
    ).first()

    if (
        entry is None
        or identity.author_serial(entry.author) != author_serial
        or not can_open_entry(request.user, entry)
    ):
        raise Http404("No such entry.")

    return entry


# Only the author can modify their own entries
def _owned_entry(request, author_serial, entry_id):
    entry = _entry_or_404(request, author_serial, entry_id)

    if request.user.pk != entry.author_id:
        raise PermissionDenied(
            "Only the author can change this entry."
        )

    return entry



# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
def _deliver(request, entry):
    #send to remote followers and say so when some could not be reached
    failed = deliver_entry_to_remote_inboxes(entry)

    if failed:
        messages.warning(
            request,
            f"Saved, but {len(failed)} remote follower(s) could not be "
            "reached. Edit and save the entry to send it again.",
        )


# Display a single entry
def entry_detail(request, author_serial, entry_id):
    entry = _entry_or_404(request, author_serial, entry_id)

    # Get remote Likes and Comments for this post
    remote_likes = RemoteInboxItem.objects.none()
    remote_comments = RemoteInboxItem.objects.none()

    if entry.fqid:
        remote_likes = RemoteInboxItem.objects.filter(
            recipient=entry.author,
            object_type="like",
            payload__object=entry.fqid,
        )

        remote_comments = RemoteInboxItem.objects.filter(
            recipient=entry.author,
            object_type="comment",
            payload__entry=entry.fqid,
        ).order_by("-received_at")

    # Count local and remote interactions
    total_likes = (
        entry.likes.count()
        + remote_likes.count()
    )

    total_comments = (
        entry.comments.count()
        + remote_comments.count()
    )

    # Render Markdown posts
    body_html = None

    if entry.content_type == Entry.ContentType.MARKDOWN:
        from . import content

        body_html = mark_safe(
            content.render_markdown(entry.content)
        )

    return render(
        request,
        "social/detail.html",
        {
            "entry": entry,
            "author_serial": author_serial,
            "body_html": body_html,
            "is_author": (
                request.user.is_authenticated
                and request.user.pk == entry.author_id
            ),

            # Remote interactions
            "remote_comments": remote_comments,
            "total_likes": total_likes,
            "total_comments": total_comments,
        },
    )

# Create a new entry
@login_required
def entry_create(request):
    form = EntryForm(
        request.POST or None,
        request.FILES or None,
    )

    if request.method == "POST" and form.is_valid():
        entry = form.save(author=request.user)
        _deliver(request, entry)
        return _to_detail(entry)

    return render(
        request,
        "social/form.html",
        {
            "form": form,
            "entry": None,
        },
    )


# Edit an existing entry
@login_required
def entry_edit(request, author_serial, entry_id):
    entry = _owned_entry(
        request,
        author_serial,
        entry_id,
    )

    form = EntryForm(
        request.POST or None,
        request.FILES or None,
        entry=entry,
    )

    if request.method == "POST" and form.is_valid():
        updated_entry = form.save(author=request.user)
        _deliver(request, updated_entry)
        return _to_detail(updated_entry)

    return render(
        request,
        "social/form.html",
        {
            "form": form,
            "entry": entry,
            "author_serial": author_serial,
        },
    )


# Soft-delete an entry
@login_required
def entry_delete(request, author_serial, entry_id):
    entry = _owned_entry(
        request,
        author_serial,
        entry_id,
    )

    if request.method == "POST":
        entry.visibility = Entry.Visibility.DELETED
        entry.save(
            update_fields=["visibility", "updated"]
        )
        deliver_entry_to_remote_inboxes(entry)

        return redirect("stream")

    return render(
        request,
        "social/entry_confirm_delete.html",
        {
            "entry": entry,
            "author_serial": author_serial,
        },
    )


# Display entries belonging to an author
def author_entry_list(request, author_serial):
    author = identity.author_from_serial(author_serial)

    if author is None:
        raise Http404("No such author.")

    entries = visible_entries_for(
        request.user,
        author,
    )

    page = Paginator(
        entries,
        ENTRIES_PER_PAGE,
    ).get_page(request.GET.get("page"))

    return render(
        request,
        "social/entry_list.html",
        {
            "author": author,
            "author_serial": author_serial,
            "page": page,
            "is_author": (
                request.user.is_authenticated
                and request.user.pk == author.pk
            ),
        },
    )


# Convert an entry to JSON
def format_entry_json(entry, request=None):
    host = identity.author_api_url(entry.author).split(
        "/api/authors/"
    )[0]

    return {
        "type": "entry",
        "title": entry.title,
        "id": (
            f"{host}/api/authors/"
            f"{identity.author_serial(entry.author)}"
            f"/entries/{entry.id}"
        ),
        "description": entry.description,
        "contentType": entry.content_type,
        "content": entry.content,
        "author": {
            "type": "author",
            "id": identity.author_api_url(entry.author),
            "displayName": entry.author.username,
            "host": f"{host}/api/",
            "profileImage": (
                getattr(
                    getattr(entry.author, "profile", None),
                    "profile_image",
                    "",
                )
            ),
        },
        "published": entry.published.isoformat(),
        "visibility": entry.visibility,
    }


# Retrieve a single public or unlisted entry as JSON
class SingleEntryDetailView(APIView):

    def get(self, request, author_serial_id, entry_id):
        entry = get_object_or_404(
            Entry.objects.select_related("author"),
            id=entry_id,
        )

        if (
            identity.author_serial(entry.author)
            != str(author_serial_id)
        ):
            return Response(
                {"detail": "Not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if entry.visibility == Entry.Visibility.DELETED:
            return Response(
                {"detail": "Not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if entry.visibility not in [
            Entry.Visibility.PUBLIC,
            Entry.Visibility.UNLISTED,
        ]:
            if not can_open_entry(request.user, entry):
                return Response(
                    {"detail": "Not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        return Response(
            format_entry_json(entry, request),
            status=status.HTTP_200_OK,
        )


# Retrieve all public entries as JSON
class PublicStreamView(APIView):

    def get(self, request):
        public_entries = Entry.objects.filter(
            visibility=Entry.Visibility.PUBLIC
        ).select_related("author").order_by("-published")

        items = [
            format_entry_json(entry, request)
            for entry in public_entries
        ]

        return Response(
            {
                "type": "public_stream",
                "items": items,
            },
            status=status.HTTP_200_OK,
        )


# Display another author's public profile
def author_profile(request, author_serial):
    author_user = get_object_or_404(
        User,
        pk=author_serial,
    )

    profile, _ = AuthorProfile.objects.get_or_create(
        user=author_user,
        defaults={
            "display_name": author_user.username,
        },
    )

    # Import public GitHub activity
    sync_github_activity(author_user)

    # Display public posts, newest first
    entries = Entry.objects.filter(
        author=author_user,
        visibility=Entry.Visibility.PUBLIC,
    ).order_by("-published")

    is_owner = (
        request.user.is_authenticated
        and request.user == author_user
    )

    return render(
        request,
        "social/author_profile.html",
        {
            "author_user": author_user,
            "profile": profile,
            "entries": entries,
            "is_owner": is_owner,
            "author_serial": author_serial,
        },
    )


# Edit your own author profile
@login_required
def author_profile_edit(request, author_serial):
    author_user = get_object_or_404(
        User,
        pk=author_serial,
    )

    # Prevent other users from editing this profile
    if request.user != author_user:
        return HttpResponseForbidden(
            "You do not have permission to edit this profile."
        )

    profile, _ = AuthorProfile.objects.get_or_create(
        user=author_user,
        defaults={
            "display_name": author_user.username,
        },
    )

    if request.method == "POST":
        form = AuthorProfileForm(
            request.POST,
            instance=profile,
        )

        if form.is_valid():
            form.save()

            return redirect(
                "social:author_profile",
                author_serial=author_serial,
            )

    else:
        form = AuthorProfileForm(instance=profile)

    return render(
        request,
        "social/profile_edit.html",
        {
            "form": form,
            "author_serial": author_serial,
            "author_user": author_user,
            "profile": profile,
        },
    )



# Like a post
@login_required
@require_POST
def entry_like(request, author_serial, entry_id):
    entry = _entry_or_404(request, author_serial, entry_id)

    # Prevent duplicate likes
    Like.objects.get_or_create(
        author=request.user,
        entry=entry,
    )

    return _to_detail(entry)


# Comment on a post
@login_required
@require_POST
def entry_comment(request, author_serial, entry_id):
    entry = _entry_or_404(request, author_serial, entry_id)

    comment_text = request.POST.get("comment", "").strip()

    if comment_text:
        Comment.objects.create(
            entry=entry,
            author=request.user,
            content=comment_text,
            content_type="text/plain",
        )

    return _to_detail(entry)


@login_required
@require_POST
def comment_like(request, author_serial, entry_id, comment_id):
    # Check that the viewer can access the entry
    entry = _entry_or_404(request, author_serial, entry_id)

    # Find the comment belonging to that entry
    comment = get_object_or_404(
        Comment,
        pk=comment_id,
        entry=entry,
    )

    # Prevent duplicate likes
    Like.objects.get_or_create(
        author=request.user,
        comment=comment,
        entry=None,
    )

    return _to_detail(entry)
