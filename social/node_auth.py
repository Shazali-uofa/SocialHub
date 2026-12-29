import base64
import binascii

from django.contrib.auth.hashers import check_password
from rest_framework.authentication import BaseAuthentication

from .models import Node


class NodeBasicAuthentication(BaseAuthentication):
    """Authenticate requests sent by trusted remote nodes."""

    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")

        if not header:
            return None

        parts = header.split(" ", 1)

        # AI Assistance
        # Co-written with Claude (Anthropic, Claude Code) 2026-11-30
        # Prompt: check node-to-node code against phase 3 user stories and fix interop problems
        #anything that is not a valid node login returns None, so the next
        #authenticator (a local user's own Basic Auth) can still try it.
        #views that need a node check isinstance(request.user, Node) themselves
        if len(parts) != 2 or parts[0].lower() != "basic":
            return None

        try:
            credentials = base64.b64decode(parts[1], validate=True).decode("utf-8")
            username, password = credentials.split(":", 1)
        except (ValueError, UnicodeDecodeError, binascii.Error):
            return None

        #usernames may repeat across nodes, so match on the password too
        for node in Node.objects.filter(username=username, is_active=True):
            if check_password(password, node.password_hash):
                return (node, None)

        return None

    def authenticate_header(self, request):
        return 'Basic realm="SocialHub Nodes"'