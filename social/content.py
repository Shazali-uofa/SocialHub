"""CommonMark rendering and image handling for entries."""
import base64
import binascii
from django.utils.safestring import mark_safe
import nh3
from django.core.exceptions import ValidationError
from markdown_it import MarkdownIt

from .models import Entry

MAX_IMAGE_BYTES = 2 * 1024 * 1024

# CommonMark is rendered on the SERVER, not with `marked` + esbuild as in Labs 1 and 3: the
# project forbids committed bundler output, markdown-it follows the CommonMark spec, and
# rendering here lets us sanitise before the HTML reaches another author's browser.
# Raw HTML inside an entry is switched off ("html": False).
_markdown = MarkdownIt("commonmark", {"html": False})

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"

# AI Assistance
# Gemini generated contetn 2026-10-31
# Link to chat: https://gemini.google.com/share/d/1XlTiI3wbONoF5iinVuD_Ae6tOhd78JHG?usp=sharing
def render_markdown(text):
    """CommonMark -> sanitised HTML (nh3 is a second layer after html:false)."""
    return nh3.clean(_markdown.render(text))

def render_remote_markdown(text):
    """Safely render CommonMark received from remote nodes."""

    if not isinstance(text, str):
        return ""

    # Sanitize remote Markdown before displaying it.
    return mark_safe(render_markdown(text))
# AI Assistance
# Gemini generated contetn 2026-10-31
# Link to chat: https://gemini.google.com/share/d/1XlTiI3wbONoF5iinVuD_Ae6tOhd78JHG?usp=sharing
def sniff_image_type(raw):
    """The content type of PNG/JPEG bytes, judged from the bytes (never from a filename)."""
    if raw.startswith(PNG_SIGNATURE):
        return Entry.ContentType.PNG
    if raw.startswith(JPEG_SIGNATURE):
        return Entry.ContentType.JPEG
    return None


# AI Assistance
# Gemini generated contetn 2026-10-31
# Link to chat: https://gemini.google.com/share/d/1XlTiI3wbONoF5iinVuD_Ae6tOhd78JHG?usp=sharing
def decode_image(content_type, content):
    """Validate an image entry's base64 `content` and return the raw bytes."""
    try:
        raw = base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError("Image content is not valid base64.")
    if not raw:
        raise ValidationError("Image is empty.")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValidationError(f"Image is larger than {MAX_IMAGE_BYTES // 1024 // 1024} MB.")
    expected = {
        Entry.ContentType.PNG: PNG_SIGNATURE,
        Entry.ContentType.JPEG: JPEG_SIGNATURE,
    }.get(content_type)
    if expected and not raw.startswith(expected):
        raise ValidationError("Image data does not match its declared content type.")
    return raw


# AI Assistance
# Gemini generated contetn 2026-10-31
# Link to chat: https://gemini.google.com/share/d/1XlTiI3wbONoF5iinVuD_Ae6tOhd78JHG?usp=sharing
def encode_image(raw):
    return base64.b64encode(raw).decode("ascii")


# AI Assistance
# Gemini generated contetn 2026-10-31
# Link to chat: https://gemini.google.com/share/d/1XlTiI3wbONoF5iinVuD_Ae6tOhd78JHG?usp=sharing
def http_content_type(content_type):
    """What to send in the Content-Type header when serving the image bytes."""
    return {
        Entry.ContentType.PNG: "image/png",
        Entry.ContentType.JPEG: "image/jpeg",
    }.get(content_type, "application/octet-stream")
