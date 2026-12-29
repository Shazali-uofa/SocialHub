from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import follow_logic as fl
from .identity import author_serial
from .serializers import AuthorSerializer
import hashlib
import logging
from urllib.parse import urlsplit
from django.core.cache import cache

from .models import Node
from .node_sender import (
    send_to_remote_inbox,
    NodeDeliveryError,
    fetch_remote_author,
)


from rest_framework.authentication import SessionAuthentication
from rest_framework.settings import api_settings
from rest_framework.decorators import authentication_classes
from rest_framework.permissions import AllowAny

from .node_auth import NodeBasicAuthentication

from .models import Node

logger = logging.getLogger(__name__)

def author_fqid(request, serial):
    #same url format the entry model uses, built from NODE_URL
    return f"{settings.NODE_URL.rstrip('/')}/api/authors/{serial}"


def clean_fqid(raw):
    #the fqid arrives percent-encoded in the url, decode it
    #some servers collapse "http://" to "http:/" so put the slash back
    fqid = unquote(raw)
    for scheme in ("http:/", "https:/"):
        if fqid.startswith(scheme) and not fqid.startswith(scheme + "/"):
            fqid = scheme + "/" + fqid[len(scheme):]
    return fqid.rstrip("/")

# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
def remote_author(fqid):
    #author object fetched from its own node with our node credentials
    #cached: 10 minutes when found, 1 minute when not, {} means not found
    key = "remote_author:" + hashlib.sha256(
        fqid.encode("utf-8")
    ).hexdigest()

    data = cache.get(key)

    if data is None:
        data = fetch_remote_author(fqid) or {}
        cache.set(key, data, 600 if data else 60)

    return data


def remote_display_name(fqid):
    value = remote_author(fqid).get("displayName")

    if isinstance(value, str) and value.strip():
        return value.strip()[:150]

    return None


def remote_profile_url(fqid):
    #spec calls the profile page "web", some nodes call it "page"
    data = remote_author(fqid)

    for web_url in (data.get("web"), data.get("page")):
        if not isinstance(web_url, str):
            continue

        try:
            web = urlsplit(web_url)
        except ValueError:
            continue

        # Keep links on the same trusted node.
        if (
            web.scheme == "https"
            and web.netloc == urlsplit(fqid).netloc
            and not web.username
            and not web.password
            and not web.query
            and not web.fragment
            and web.path.startswith("/")
            and not web.path.startswith("//")
        ):
            return web_url

    return None


def author_object(fqid):
    #real author data for authors on this node, a minimal stand-in for remote ones
    prefix = f"{settings.NODE_URL.rstrip('/')}/api/authors/"
    if fqid.startswith(prefix):
        try:
            user = get_user_model().objects.filter(pk=author_serial(fqid)).first()
        except (ValueError, TypeError):
            user = None   #serial wasn't a valid pk
        if user is not None:
            data = dict(AuthorSerializer(user).data)
            data["id"] = fqid   #keep the id equal to the fqid we looked them up by
            return data
    host = fqid.split("/api/authors/")[0] + "/api/"
    return {
        "type": "author",
        "id": fqid,
        "host": host,
        "displayName": remote_display_name(fqid) or fqid.rsplit("/", 1)[-1],
        "web": remote_profile_url(fqid) or "",
        "github": "",
        "profileImage": "",
    }


def follow_object(follow):
    #follow request object from the spec
    return {
        "type": "follow",
        "summary": f"{follow.actor_fqid} wants to follow {follow.object_fqid}",
        "actor": author_object(follow.actor_fqid),
        "object": author_object(follow.object_fqid),
    }

def outbound_follow(kind, follower_fqid, followee_fqid):
    """Message for another node, with full slash-terminated IDs.
    kind: follow | accept | reject | unfollow"""
    follower = dict(author_object(follower_fqid))
    followee = dict(author_object(followee_fqid))
    follower["id"] = follower_fqid.rstrip("/") + "/"
    followee["id"] = followee_fqid.rstrip("/") + "/"
    f_name, t_name = follower.get("displayName"), followee.get("displayName")

    follow = {
        "type": "follow",
        "summary": f"{f_name} wants to follow {t_name}",
        "actor": follower,
        "object": followee,
    }

    if kind == "follow":
        return follow
    if kind == "unfollow":
        return {
            "type": "unfollow",
            "summary": f"{f_name} stopped following {t_name}",
            "actor": follower,
            "object": followee,
        }

    # accept / reject: actor is the one who decided (the followee),
    # object is the follow being answered.
    verb = "accepted" if kind == "accept" else "rejected"
    return {
        "type": kind,
        "summary": f"{t_name} {verb} {f_name}'s follow request",
        "actor": followee,
        "object": follow,
    }

def is_owner(request, serial):
    #true if the logged-in user is the author the url is about
    return author_serial(request.user) == str(serial)


def not_owner():
    return Response({"detail": "you can only manage your own follows"}, status=403)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_list(request, serial):
    if not is_owner(request, serial):
        return not_owner()
    #authors this author is following (accepted)
    me = author_fqid(request, serial)
    items = [author_object(f.object_fqid) for f in fl.get_following(me)]
    return Response({"type": "following", "following": items})

@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def following_detail(request, serial, foreign_fqid):
    if not is_owner(request, serial):
        return not_owner()

    me = author_fqid(request, serial)
    other = clean_fqid(foreign_fqid)

    local_prefix = f"{settings.NODE_URL.rstrip('/')}/api/authors/"
    is_remote = not other.startswith(local_prefix)

    if request.method == "GET":
        # 200 if I am following them (accepted), otherwise 404
        if fl.is_following(me, other):
            return Response(author_object(other))
        return Response({"detail": "not following"}, status=404)

    if request.method == "PUT":
        if other == me:
            return Response({"detail": "Cannot follow yourself"}, status=400)

        # Remote: deliver first, and only store the request if the
        # other node accepted it. A failed delivery stores nothing.
        if is_remote:
            try:
                send_to_remote_inbox(
                    other,
                    outbound_follow("follow", me, other),
                )
            except NodeDeliveryError as error:
                return Response(
                    {
                        "detail": "Remote delivery failed; follow not saved.",
                        "error": str(error),
                    },
                    status=502,
                )

        try:
            follow, created = fl.request_follow(me, other)
        except ValueError as error:
            return Response({"detail": str(error)}, status=400)

        return Response(
            follow_object(follow),
            status=201 if created else 200,
        )

    # DELETE: cancel a pending request or unfollow
    # (also ends any friendship)
    if not fl.unfollow(me, other):
        return Response({"detail": "not following"}, status=404)

    # Tell the remote node so it drops us and stops sending entries.
    # The local removal stands even if this fails.
    if is_remote:
        try:
            send_to_remote_inbox(
                other,
                outbound_follow("unfollow", me, other),
            )
        except NodeDeliveryError as error:
            logger.warning(
                "Could not send unfollow for %s to %s: %s",
                me,
                other,
                error,
            )

    return Response(status=204)

@api_view(["GET"])
@permission_classes([AllowAny])
def followers_list(request, serial):
    #any logged-in user or trusted node may read a follower list
    if not isinstance(request.user, Node) and not request.user.is_authenticated:
        return Response({"detail": "Authentication required"}, status=401)

    me = author_fqid(request, serial)
    items = [author_object(f.actor_fqid) for f in fl.get_followers(me)]
    return Response({"type": "followers", "followers": items})



def node_owns(node, fqid):
    #true if this author url lives on the given node
    base = node.url.rstrip("/") + "/"
    return clean_fqid(fqid).startswith(base)


@api_view(["GET", "PUT", "DELETE"])
@authentication_classes([
    NodeBasicAuthentication,
    *api_settings.DEFAULT_AUTHENTICATION_CLASSES,
])
@permission_classes([AllowAny])
def followers_detail(request, serial, foreign_fqid):
    # A registered remote node may check follower status.
    is_node = isinstance(request.user, Node)

    # A logged-in local user may also access this endpoint.
    is_local_user = bool(
        getattr(request.user, "is_authenticated", False)
    ) and not is_node

    if not is_node and not is_local_user:
        return Response(
            {"detail": "Authentication required"},
            status=401,
        )

    # Only the local author can approve or remove followers.
    if request.method in ("PUT", "DELETE"):
        if is_node:
            #a node may only remove one of its own authors as a follower
            if request.method != "DELETE" or not node_owns(request.user, foreign_fqid):
                return not_owner()
        elif not is_owner(request, serial):
            return not_owner()

    me = author_fqid(request, serial)
    other = clean_fqid(foreign_fqid)

    if request.method == "GET":
        if fl.is_following(other, me):
            data = dict(author_object(other))
            data["id"] = other + "/" if unquote(foreign_fqid).endswith("/") else other
            return Response(data)
            #return Response(author_object(other))

        return Response(
            {"detail": "not a follower"},
            status=404,
        )

    if request.method == "PUT":
        if fl.accept(other, me):
            return Response(author_object(other))

        return Response(
            {"detail": "no matching follow request"},
            status=404,
        )

    if is_node:
        #the follower left on their own node, so just remove the row
        #(deny would mark it rejected and block a future follow)
        if fl.unfollow(other, me):
            return Response(status=204)
        return Response({"detail": "not a follower"}, status=404)

    if fl.deny(other, me) or fl.unfollow(other, me):
        return Response(status=204)

    return Response(
        {"detail": "no matching request or follower"},
        status=404,
    )



@api_view(["GET"])
@permission_classes([IsAuthenticated])
def follow_requests(request, serial):
    if not is_owner(request, serial):
        return not_owner()
    #pending requests sent to this author
    me = author_fqid(request, serial)
    items = [follow_object(f) for f in fl.get_follow_requests(me)]
    return Response({"type": "follow_requests", "items": items})
