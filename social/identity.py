from urllib.parse import urlparse
from django.db import models
from django.conf import settings
from django.contrib.auth import get_user_model

# AI Assistance
# Gemini generation 2026-10-24
# Link to chat: https://gemini.google.com/share/d/1Zjy4KOvK18sesT1T8dPl6mCiy8ayeY7z?usp=sharing
def author_serial(author) -> str:
    """Extracts a string local serial ID from a User instance, raw ID, or FQID URL."""
    if author is None:
        return ""

    # Case 1: Django Model Instance (e.g., User or custom Author model)
    if isinstance(author, models.Model):
        return str(author.pk)

    # Case 2: String representation (could be raw ID or full FQID URL)
    author_str = str(author).strip().rstrip("/")

    # If it's a full URL (e.g., "http://localhost:8000/api/authors/123"), extract trailing path segment
    if author_str.startswith(("http://", "https://")):
        path = urlparse(author_str).path.rstrip("/")
        return path.split("/")[-1]

    # Case 3: Plain string or UUID
    return author_str

def author_api_url(author):
    return f"{settings.NODE_URL.rstrip('/')}/api/authors/{author_serial(author)}"


def author_fqid_from_serial(serial):
    return f"{settings.NODE_URL.rstrip('/')}/api/authors/{serial}"


def author_web_url(author):
    return f"{settings.NODE_URL.rstrip('/')}/authors/{author_serial(author)}"


def entry_web_url(entry):
    return f"{settings.NODE_URL.rstrip('/')}/authors/{author_serial(entry.author)}/entries/{entry.id}"


def author_from_serial(serial):
    User = get_user_model()
    try:
        return User.objects.get(pk=serial)
    except (User.DoesNotExist, ValueError):
        return None
