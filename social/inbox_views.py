from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status

from .node_auth import NodeBasicAuthentication
from . import follow_logic as fl
from .identity import author_serial
from .models import Node, RemoteInboxItem

def get_author_id(author):
    # Extract the full URL identifying the author.
    if not isinstance(author, dict):
        return None

    author_id = author.get("id")

    if not isinstance(author_id, str):
        return None

    return author_id.rstrip("/")


def belongs_to_node(author_id, node_url):
    # Ensure the sender is claiming an author on their own node.
    author_url = urlsplit(author_id)
    trusted_url = urlsplit(node_url)

    if author_url.scheme not in ("http", "https"):
        return False

    if author_url.scheme != trusted_url.scheme:
        return False

    if author_url.netloc != trusted_url.netloc:
        return False

    base_path = trusted_url.path.rstrip("/")
    return author_url.path.startswith(
        base_path + "/api/authors/"
    )

def follow_parties(data):
    """
    Return (follower_id, followee_id) from an accept/reject/unfollow message.

    Handles two shapes:
      flat:     {"type": "accept", "actor": <follower>, "object": <followee>}
      wrapped:  {"type": "accept", "actor": <followee>,
                 "object": {"type": "follow", "actor": <follower>, "object": <followee>}}
    """
    inner = data.get("object")

    if isinstance(inner, dict) and str(inner.get("type", "")).lower() == "follow":
        return (
            get_author_id(inner.get("actor")),
            get_author_id(inner.get("object")),
        )

    return get_author_id(data.get("actor")), get_author_id(inner)


@api_view(["POST"])
@authentication_classes([NodeBasicAuthentication])
@permission_classes([AllowAny])
def author_inbox(request, serial):
    # Require valid remote-node authentication.
    if not isinstance(request.user, Node):
        return Response(
            {"detail": "Valid node authentication required."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    # The inbox must belong to an author on this server.
    User = get_user_model()

    try:
        local_serial = author_serial(serial)
        local_author = User.objects.filter(pk=local_serial).first()
    except (ValueError, TypeError):
        local_author = None

    if local_author is None:
        return Response(
            {"detail": "Author not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    object_type = str(request.data.get("type", "")).lower()

    if object_type == "follow":
        actor_id = get_author_id(request.data.get("actor"))
        object_id = get_author_id(request.data.get("object"))

        if not actor_id or not object_id:
            return Response(
                {"detail": "Invalid Follow object."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # The request must target this inbox's author.
        expected_id = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{local_serial}"
        )

        if object_id != expected_id:
            return Response(
                {"detail": "Follow target does not match inbox."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Don't allow Node B to impersonate Node C's authors.
        if not belongs_to_node(actor_id, request.user.url):
            return Response(
                {"detail": "Actor does not belong to sending node."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            follow, created = fl.request_follow(
                actor_id,
                object_id,
            )
        except ValueError as error:
            return Response(
                {"detail": str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "detail": "Follow request received.",
                "created": created,
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )


    if object_type in ("entry", "like", "comment"):
        # Every remote object must have an author and full URL ID.
        author_id = get_author_id(request.data.get("author"))
        object_id = request.data.get("id")

        if not author_id or not isinstance(object_id, str) or not object_id:
            return Response(
                {"detail": "Missing author or object ID."},
                status=400,
            )

        object_id = object_id.rstrip("/")

        # Both the author and object must belong to the sending node.
        if (
            not belongs_to_node(author_id, request.user.url)
            or not belongs_to_node(object_id, request.user.url)
        ):
            return Response(
                {"detail": "Invalid remote author or object."},
                status=403,
            )

        # Prevent an author from claiming another author's object.
        if not object_id.startswith(author_id + "/"):
            return Response(
                {"detail": "Object ID does not match author."},
                status=400,
            )

        # Check required fields for each object type.
        if object_type == "entry":
            if (
                not isinstance(request.data.get("contentType"), str)
                or request.data.get("visibility") not in (
                    "PUBLIC", "FRIENDS", "UNLISTED", "DELETED"
                )
            ):
                return Response(
                    {"detail": "Invalid Entry object."},
                    status=400,
                )

        elif object_type == "comment":
            if (
                not isinstance(request.data.get("comment"), str)
                or not isinstance(request.data.get("entry"), str)
            ):
                return Response(
                    {"detail": "Invalid Comment object."},
                    status=400,
                )

        elif object_type == "like":
            if not isinstance(request.data.get("object"), str):
                return Response(
                    {"detail": "Invalid Like object."},
                    status=400,
                )

        # Do not let one node overwrite another node's stored object.
        existing = RemoteInboxItem.objects.filter(
            recipient=local_author,
            object_fqid=object_id,
        ).first()

        if existing and existing.sender_node_id != request.user.pk:
            return Response(
                {"detail": "Object belongs to another node."},
                status=403,
            )

        # Save the object, or update it if it already exists.
        item, created = RemoteInboxItem.objects.update_or_create(
            recipient=local_author,
            object_fqid=object_id,
            defaults={
                "sender_node": request.user,
                "author_fqid": author_id,
                "object_type": object_type,
                "payload": dict(request.data),
            },
        )

        return Response(
            {
                "detail": "Remote object stored.",
                "created": created,
                "id": item.object_fqid,
            },
            status=201 if created else 200,
        )
    
    if object_type in ("accept", "reject", "unfollow"):
        follower_id, followee_id = follow_parties(request.data)

        if not follower_id or not followee_id:
            return Response(
                {"detail": f"Invalid {object_type} object."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        local_id = (
            f"{settings.NODE_URL.rstrip('/')}"
            f"/api/authors/{local_serial}"
        )

        if object_type == "unfollow":
            # A remote author stopped following our author.
            if followee_id != local_id:
                return Response(
                    {"detail": "Target does not match inbox."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not belongs_to_node(follower_id, request.user.url):
                return Response(
                    {"detail": "Actor does not belong to sending node."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            fl.unfollow(follower_id, local_id)

        else:
            # A remote author answered our author's follow request.
            if follower_id != local_id:
                return Response(
                    {"detail": "Target does not match inbox."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not belongs_to_node(followee_id, request.user.url):
                return Response(
                    {"detail": "Author does not belong to sending node."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            if object_type == "accept":
                fl.accept(local_id, followee_id)
            else:
                # Delete rather than mark rejected, so we can re-request later.
                fl.unfollow(local_id, followee_id)

        return Response(
            {"detail": f"{object_type.capitalize()} processed."},
            status=status.HTTP_200_OK,
        )

    return Response(
        {"detail": "Unsupported object type."},
        status=status.HTTP_400_BAD_REQUEST,
    )
