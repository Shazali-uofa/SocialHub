import logging
import re
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import follow_logic as fl
from .models import Node, Follow
from .follow_views import clean_fqid, author_object, outbound_follow
from .viewer_context import local_pk, user_fqid
from .node_sender import (
    send_to_remote_inbox,
    NodeDeliveryError,
    remote_has_follower,
    remove_remote_follower,
)

logger = logging.getLogger(__name__)


def person(fqid):
    data = author_object(fqid)

    return {
        "fqid": fqid,
        "name": data["displayName"],
        "pk": local_pk(fqid),
        "profile_url": data.get("web"),
    }


def local_user(pk):
    # Find a local author or return 404.
    User = get_user_model()

    try:
        return User.objects.get(pk=pk)
    except (User.DoesNotExist, ValueError, TypeError):
        raise Http404("No such author")


def back(request):
    # Only redirect to pages on our own website.
    target = request.POST.get("next", "")

    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(target)

    return redirect("friends:list")


def sync_remote_following(me):
    """
    Confirm pending outgoing follows with remote nodes.
    Only mark accepted when the remote node confirms.
    """

    pending = Follow.objects.filter(
        actor_fqid=me,
        state=Follow.REQUESTING,
    )

    for follow in pending:
        # Only check remote authors.
        if local_pk(follow.object_fqid) is not None:
            continue

        confirmed = remote_has_follower(
            follow.object_fqid,
            me,
        )

        if confirmed is True:
            Follow.objects.filter(
                pk=follow.pk,
                state=Follow.REQUESTING,
            ).update(state=Follow.ACCEPTED)


@login_required
def friends_following(request):
    me = user_fqid(request.user)

    sync_remote_following(me)

    followers = [
        f.actor_fqid
        for f in fl.get_followers(me).order_by("-created")
    ]

    following = [
        f.object_fqid
        for f in fl.get_following(me).order_by("-created")
    ]

    pending = [
        f.actor_fqid
        for f in fl.get_follow_requests(me).order_by("-created")
    ]

    # Mutual accepted follows are friendships.
    following_set = set(following)
    followers_set = set(followers)
    friends = followers_set & following_set

    def follower_info(fqid):
        is_following = fqid in following_set

        is_requested = (
            not is_following
            and fl.get_follow_requests(fqid).filter(
                actor_fqid=me
            ).exists()
        )

        return dict(
            person(fqid),
            is_friend=fqid in friends,
            is_following=is_following,
            is_requested=is_requested,
        )

    return render(
        request,
        "social/friends-following.html",
        {
            "followers": [
                follower_info(fqid)
                for fqid in followers
            ],
            "following": [
                dict(person(fqid), is_friend=fqid in friends)
                for fqid in following
            ],
            "requests": [
                person(fqid)
                for fqid in pending
            ],
            "friend_count": len(friends),
        },
    )


@login_required
@require_POST
def follow(request, pk):
    # Send a local follow request.
    target = local_user(pk)

    try:
        fl.request_follow(
            user_fqid(request.user),
            user_fqid(target),
        )
    except ValueError:
        pass

    return back(request)


@login_required
@require_POST
def unfollow(request, pk):
    # Remove a local follow relationship.
    fl.unfollow(
        user_fqid(request.user),
        user_fqid(local_user(pk)),
    )

    return back(request)


@login_required
@require_POST
def approve(request, pk):
    # Approve a local follow request.
    fl.accept(
        user_fqid(local_user(pk)),
        user_fqid(request.user),
    )

    return back(request)


@login_required
@require_POST
def deny(request, pk):
    # Deny a local follow request.
    fl.deny(
        user_fqid(local_user(pk)),
        user_fqid(request.user),
    )

    return back(request)


@login_required
@require_POST
def follow_remote(request):
    remote_url = request.POST.get(
        "remote_url", ""
    ).strip().rstrip("/")

    parsed = urlsplit(remote_url)

    # AI Assistance
    # Co-written with Claude (Anthropic, Claude Code) 2026-11-30
    # Prompt: check node-to-node code against phase 3 user stories and fix interop problems
    #people paste the profile page (/authors/<id>) as often as the api id
    #(/api/authors/<id>), both name the same author
    profile = re.fullmatch(r"(?:/api)?/authors/([^/]+)", parsed.path)

    if profile:
        remote_url = (
            f"{parsed.scheme}://{parsed.netloc}"
            f"/api/authors/{profile.group(1)}"
        )
        parsed = urlsplit(remote_url)

    # Only allow configured and active HTTPS nodes.
    node_url = f"{parsed.scheme}://{parsed.netloc}"

    node_exists = Node.objects.filter(
        url=node_url,
        is_active=True,
    ).exists()

    path = parsed.path.split("/")

    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or len(path) != 4
        or path[1:3] != ["api", "authors"]
        or not path[3]
        or not node_exists
        or node_url == settings.NODE_URL.rstrip("/")
    ):
        messages.error(
            request,
            "Enter an author URL from a trusted remote node.",
        )

        return redirect("friends:list")

    try:
        me = user_fqid(request.user)

        # Send a follow request to the remote inbox.
        status_code = send_to_remote_inbox(
            remote_url,
            outbound_follow("follow", me, remote_url),
        )

        if status_code not in (200, 201, 202, 204):
            raise NodeDeliveryError(
                f"Remote node returned HTTP {status_code}."
            )

        # Store the outgoing follow locally.
        fl.request_follow(me, remote_url)

        messages.success(
            request,
            "Remote follow request sent!",
        )

    except (ValueError, NodeDeliveryError) as error:
        messages.error(
            request,
            f"Follow request failed: {error}",
        )

    return redirect("friends:list")


@login_required
@require_POST
def respond_remote_follow(request):
    actor_fqid = clean_fqid(
        request.POST.get("actor_fqid", "")
    )

    me = user_fqid(request.user)

    # Only respond to existing incoming follow requests.
    if not actor_fqid or not fl.get_follow_requests(me).filter(
        actor_fqid=actor_fqid
    ).exists():
        raise Http404("No pending follow request")

    action = request.POST.get("action")

    if action == "approve":
        fl.accept(actor_fqid, me)
        kind = "accept"

    elif action == "deny":
        fl.deny(actor_fqid, me)
        kind = "reject"

    else:
        raise Http404("Invalid action")

    # Notify the remote node about our decision.
    if local_pk(actor_fqid) is None:
        try:
            status_code = send_to_remote_inbox(
                actor_fqid,
                outbound_follow(kind, actor_fqid, me),
            )

            if status_code not in (200, 201, 202, 204):
                raise NodeDeliveryError(
                    f"Remote node returned HTTP {status_code}."
                )

        except NodeDeliveryError as error:
            #the spec does not require telling the other node: it finds out
            #by asking our followers endpoint, so this is not a user problem
            logger.info(
                "Could not send %s to %s: %s",
                kind,
                actor_fqid,
                error,
            )

    return back(request)


@login_required
@require_POST
def unfollow_remote(request):
    # Normalize the remote author's ID.
    remote_fqid = clean_fqid(
        request.POST.get("remote_fqid", "")
    )

    me = user_fqid(request.user)

    # Only unfollow an author we are already following.
    if not fl.get_following(me).filter(
        object_fqid=remote_fqid
    ).exists():
        raise Http404("You are not following this author")

    # Always remove the local relationship first.
    fl.unfollow(me, remote_fqid)

    updated = False

    try:
        # Phase 3: Send an unfollow object to the remote inbox.
        status_code = send_to_remote_inbox(
            remote_fqid,
            outbound_follow("unfollow", me, remote_fqid),
        )

        updated = status_code in (200, 201, 202, 204)

    except NodeDeliveryError as error:
        cause = error.__cause__
        status_code = getattr(cause, "code", None)

        # Phase 2 fallback for nodes that reject inbox unfollow.
        if status_code in (400, 404, 405, 501):
            updated = remove_remote_follower(
                remote_fqid,
                me,
            )

    # Local unfollow remains successful even if delivery fails.
    if not updated:
        messages.warning(
            request,
            "Unfollowed here, but the remote server "
            "could not be updated.",
        )

    return redirect("friends:list")