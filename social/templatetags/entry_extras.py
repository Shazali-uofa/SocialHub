from django import template
from django.utils.safestring import mark_safe
import markdown
import nh3

from social import content

register = template.Library()

# AI Generation
# Gemini generated code 2026-10-27
# Link to chat: https://gemini.google.com/share/d/1SSMLckFYmkpWJmz7672qMXUZ-ZxmwyRj?usp=sharing
@register.filter
def render_entry_content(entry):
    """
    Renders entry content as sanitized HTML if contentType is CommonMark/Markdown.
    Otherwise, returns plain text safely.
    """
    if entry.content_type == "text/markdown":
        return mark_safe(content.render_markdown(entry.content))
    
    # Return plain text as-is (Django will auto-escape HTML tags in the template)
    return entry.content
