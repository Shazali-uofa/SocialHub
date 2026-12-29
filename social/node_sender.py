import base64
import json
import re
import logging

from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, quote

from django.conf import settings

from .models import Node, Follow, Entry, RemoteEntryDelivery
from .node_crypto import decrypt_password
from . import identity, follow_logic
from .serializers import (
    EntrySerializer,
    CommentSerializer,
    LikeSerializer,
)


logger = logging.getLogger(__name__)

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def _extract_recipient_fqid(item, author_fqid):
    """Normalize a Follow instance or FQID into a clean URL."""

    if isinstance(item, str):
        return item.rstrip("/")

    if isinstance(item, Follow):
        actor = item.actor_fqid.rstrip("/")
        target = item.object_fqid.rstrip("/")

        return target if actor == author_fqid else actor

    return None


class NodeDeliveryError(Exception):
    """Raised when delivery to a remote node fails."""


class NoRedirect(HTTPRedirectHandler):
    """Prevent Basic Auth credentials being forwarded through redirects."""

    def redirect_request(
        self, request, fp, code, msg, headers, newurl
    ):
        return None


def send_to_remote_inbox(author_fqid, payload):
    """
    Send JSON data to a remote author's inbox using HTTP Basic Auth.

    Supports inbox endpoints with and without trailing slashes.
    """

    # Validate the remote author's URL.
    if not isinstance(author_fqid, str):
        raise NodeDeliveryError("Invalid remote author URL.")

    author_fqid = author_fqid.rstrip("/")
    parsed = urlsplit(author_fqid)

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(
            r"/api/authors/[^/]+", parsed.path
        )
    ):
        raise NodeDeliveryError("Invalid remote author URL.")

    # Find an active and trusted remote node.
    base_url = f"{parsed.scheme}://{parsed.netloc}"

    node = Node.objects.filter(
        url=base_url,
        is_active=True,
    ).first()

    if node is None:
        raise NodeDeliveryError(
            "Remote node is not configured or is disabled."
        )

    # Check outgoing authentication credentials.
    if (
        not node.outgoing_username
        or not node.outgoing_password_encrypted
    ):
        raise NodeDeliveryError(
            "Outgoing credentials are missing."
        )

    try:
        password = decrypt_password(
            node.outgoing_password_encrypted
        )
    except ValueError as error:
        #missing or changed NODE_ENCRYPTION_KEY must not crash the page
        raise NodeDeliveryError(str(error)) from error

    credentials = base64.b64encode(
        f"{node.outgoing_username}:{password}".encode("utf-8")
    ).decode("ascii")

    # Support both inbox endpoint formats.
    inbox_urls = [
        f"{author_fqid}/inbox",
        f"{author_fqid}/inbox/",
    ]

    opener = build_opener(NoRedirect)

    for index, inbox_url in enumerate(inbox_urls):

        request = Request(
            inbox_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Basic {credentials}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with opener.open(request, timeout=10) as response:
                return response.status

        except HTTPError as error:

            # Try the alternate inbox endpoint when appropriate.
            alternate = index == 0 and (
                error.code in (404, 405)
                or (
                    error.code in (301, 302, 307, 308)
                    and error.headers is not None
                    and error.headers.get("Location") in (
                        inbox_urls[1],
                        urlsplit(inbox_urls[1]).path,
                    )
                )
            )

            error.close()

            if alternate:
                continue

            raise NodeDeliveryError(
                f"Remote node returned HTTP {error.code}."
            ) from error

        except (URLError, OSError) as error:
            raise NodeDeliveryError(
                "Could not connect to remote node."
            ) from error


# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
AUTHOR_PATH = r"/api/authors/[^/]+"


def _node_request(url, method="GET"):
    """
    Call a trusted remote node with our Basic Auth credentials.

    Tries the url without and then with a trailing slash, because nodes
    differ. A redirect is never followed, the other form is tried instead.

    Returns (status, json): status is None when the node is untrusted,
    not configured or unreachable, json is None when there is no JSON body.
    """
    if not isinstance(url, str):
        return None, None

    try:
        parsed = urlsplit(url)
    except ValueError:
        return None, None

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return None, None

    #only talk to active, configured nodes
    node = Node.objects.filter(
        url=f"{parsed.scheme}://{parsed.netloc}",
        is_active=True,
    ).first()

    if (
        node is None
        or not node.outgoing_username
        or not node.outgoing_password_encrypted
    ):
        return None, None

    try:
        password = decrypt_password(node.outgoing_password_encrypted)
    except ValueError as error:
        logger.warning("Cannot read password for %s: %s", node.url, error)
        return None, None

    credentials = base64.b64encode(
        f"{node.outgoing_username}:{password}".encode("utf-8")
    ).decode("ascii")

    opener = build_opener(NoRedirect)
    base = url.rstrip("/")
    last_status = None

    for candidate in (base, base + "/"):
        request = Request(
            candidate,
            headers={
                "Authorization": f"Basic {credentials}",
                "Accept": "application/json",
            },
            method=method,
        )

        try:
            with opener.open(request, timeout=5) as response:
                try:
                    data = json.loads(response.read() or b"null")
                except ValueError:
                    data = None

                return response.status, data

        except HTTPError as error:
            error.close()
            last_status = error.code

            #the other slash form may be the real route
            if error.code in (301, 302, 307, 308, 404, 405):
                continue

            return error.code, None

        except (URLError, OSError):
            return None, None

    return last_status, None


def _author_fqid_or_none(author_fqid):
    #a clean https://node/api/authors/<id> url, or None
    if not isinstance(author_fqid, str):
        return None

    author_fqid = author_fqid.rstrip("/")

    try:
        path = urlsplit(author_fqid).path
    except ValueError:
        return None

    return author_fqid if re.fullmatch(AUTHOR_PATH, path) else None


def remote_has_follower(author_fqid, follower_fqid):
    """
    Check whether a remote author has accepted a follower.

    Returns:
        True: Follow confirmed.
        False: Remote node says not a follower (404).
        None: Verification failed.
    """

    author_fqid = _author_fqid_or_none(author_fqid)

    if author_fqid is None or not isinstance(follower_fqid, str):
        return None

    follower = follower_fqid.rstrip("/")

    #different nodes store our id with or without the last slash
    for candidate in (follower, follower + "/"):
        status_code, data = _node_request(
            f"{author_fqid}/followers/{quote(candidate, safe='')}"
        )

        if status_code == 404:
            continue

        if status_code != 200:
            return None

        #200 means "is a follower". bodies differ between teams, so only
        #refuse when the node clearly answered about someone else
        returned_id = data.get("id") if isinstance(data, dict) else None

        if (
            isinstance(returned_id, str)
            and returned_id.rstrip("/") != follower
        ):
            return None

        return True

    return False


def remove_remote_follower(author_fqid, follower_fqid):
    """
    Notify a remote node that an author has unfollowed it.

    Used as a fallback for nodes that support DELETE.
    """

    author_fqid = _author_fqid_or_none(author_fqid)

    if author_fqid is None or not isinstance(follower_fqid, str):
        return False

    status_code, _ = _node_request(
        f"{author_fqid}/followers/{quote(follower_fqid, safe='')}",
        method="DELETE",
    )

    #404 means the remote node already had no such follower
    return status_code in (200, 202, 204, 404)


def fetch_remote_author(author_fqid):
    """Author object from its own node, or None."""

    author_fqid = _author_fqid_or_none(author_fqid)

    if author_fqid is None:
        return None

    status_code, data = _node_request(author_fqid)

    if (
        status_code == 200
        and isinstance(data, dict)
        and isinstance(data.get("id"), str)
        and data["id"].rstrip("/") == author_fqid
    ):
        return data

    return None


def fetch_remote_like_count(entry_fqid):
    """Number of likes a remote entry has on its own node, or None."""

    if not isinstance(entry_fqid, str):
        return None

    status_code, data = _node_request(
        f"{entry_fqid.rstrip('/')}/likes"
    )

    if status_code != 200 or not isinstance(data, dict):
        return None

    count = data.get("count")

    if isinstance(count, int) and count >= 0:
        return count

    likes = data.get("src", data.get("items"))

    return len(likes) if isinstance(likes, list) else None


# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def get_remote_entry_recipients(entry):
    """
    Determine which remote authors should receive an entry
    based on its visibility.
    """

    author_fqid = identity.author_api_url(
        entry.author
    ).rstrip("/")

    if entry.visibility in (
        Entry.Visibility.PUBLIC,
        Entry.Visibility.UNLISTED,
        Entry.Visibility.DELETED,
    ):
        relationships = follow_logic.get_followers(
            author_fqid
        )

    elif entry.visibility == Entry.Visibility.FRIENDS:
        relationships = follow_logic.get_friends(
            author_fqid
        )

    else:
        return []

    local_prefix = f"{settings.NODE_URL.rstrip('/')}/"

    recipients = []
    seen = set()

    for rel in relationships:

        recipient_fqid = rel.actor_fqid.rstrip("/")

        # Skip invalid, local and duplicate recipients.
        if (
            not recipient_fqid
            or recipient_fqid == author_fqid
            or recipient_fqid.startswith(local_prefix)
            or recipient_fqid in seen
        ):
            continue

        seen.add(recipient_fqid)
        recipients.append(recipient_fqid)

    return recipients

# AI Assistance
# Gemini Generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def deliver_entry_to_remote_inboxes(entry):
    """
    Deliver entries to eligible remote followers and friends.

    Edited and deleted entries are also delivered to previous
    recipients, even if they have unfollowed.

    Returns the recipients that could not be reached.
    """

    # Find all previous delivery recipients.
    previous_recipients = set(
        RemoteEntryDelivery.objects.filter(
            entry=entry
        ).values_list(
            "recipient_fqid",
            flat=True,
        )
    )

    # Deleted posts only need to notify previous recipients.
    if entry.visibility == Entry.Visibility.DELETED:
        current_recipients = set()

    else:
        current_recipients = set(
            get_remote_entry_recipients(entry)
        )

    # Combine previous and current recipients.
    recipients = previous_recipients | current_recipients

    if not recipients:
        return []

    # Generate the author's full API URL.
    author_fqid = identity.author_api_url(
        entry.author
    ).rstrip("/")

    # Serialize the entry into an API-compatible payload.
    payload = dict(EntrySerializer(entry).data)

    author = dict(payload.get("author") or {})

    # Preserve the existing outgoing ID convention.
    author["id"] = author_fqid + "/"

    payload["author"] = author
    payload["id"] = entry.fqid

    #the spec's entry object carries its first comments and likes
    comments = entry.comments.all()
    likes = entry.likes.all()

    payload["comments"] = {
        "type": "comments",
        "web": payload.get("web"),
        "id": f"{entry.fqid}/comments",
        "page_number": 1,
        "size": 5,
        "count": comments.count(),
        "src": CommentSerializer(comments[:5], many=True).data,
    }
    payload["likes"] = {
        "type": "likes",
        "web": payload.get("web"),
        "id": f"{entry.fqid}/likes",
        "page_number": 1,
        "size": 5,
        "count": likes.count(),
        "src": LikeSerializer(likes[:5], many=True).data,
    }

    failed = []

    for recipient_fqid in sorted(recipients):

        # Keep track of remote delivery attempts.
        delivery, _ = RemoteEntryDelivery.objects.get_or_create(
            entry=entry,
            recipient_fqid=recipient_fqid,
        )

        outgoing_payload = dict(payload)

        # Notify remote nodes when an entry is deleted.
        if entry.visibility == Entry.Visibility.DELETED:

            outgoing_payload["visibility"] = "DELETED"
            outgoing_payload["content"] = ""

        # Revoke access when a recipient is no longer eligible.
        elif (
            entry.visibility == Entry.Visibility.FRIENDS
            and recipient_fqid not in current_recipients
        ):
            outgoing_payload["visibility"] = "DELETED"
            outgoing_payload["content"] = ""

        try:
            status_code = send_to_remote_inbox(
                recipient_fqid,
                outgoing_payload,
            )

            # Accept successful delivery responses.
            if status_code not in (200, 201, 202, 204):
                raise NodeDeliveryError(
                    f"Remote node returned HTTP {status_code}."
                )

        except (NodeDeliveryError, OSError, ValueError) as error:

            # Record delivery failures without blocking other nodes.
            delivery.last_delivery_succeeded = False
            delivery.last_error = str(error)
            failed.append(recipient_fqid)

            logger.warning(
                "Could not deliver entry %s to %s: %s",
                entry.pk,
                recipient_fqid,
                error,
            )

        else:

            # Record successful delivery.
            delivery.last_delivery_succeeded = True
            delivery.last_error = ""

        delivery.save()

    return failed


def fetch_remote_comments(entry_fqid):
    """Retrieve comments from a trusted remote node."""

    parsed = urlsplit(entry_fqid)

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(
            r"/api/authors/[^/]+/entries/[^/]+",
            parsed.path.rstrip("/")
        )
    ):
        return []

    status_code, data = _node_request(
        f"{entry_fqid.rstrip('/')}/comments"
    )

    if status_code == 200 and isinstance(data, dict):
        comments = data.get("src", data.get("comments", []))

        if isinstance(comments, list):
            return comments

    return []
