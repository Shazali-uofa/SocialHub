from django import template

from .. import follow_logic as fl
from ..viewer_context import user_fqid

register = template.Library()


@register.inclusion_tag("social/follow_button.html", takes_context=True)
def follow_button(context, target):
    #shows the right follow / unfollow button for the logged-in viewer and this author
    request = context["request"]
    viewer = request.user

    if not viewer.is_authenticated:
        state = "anonymous"
    elif viewer.pk == target.pk:
        state = "self"
    else:
        me, other = user_fqid(viewer), user_fqid(target)
        #friends first, otherwise the state of my follow: none, requesting, accepted, rejected
        state = "friends" if fl.are_friends(me, other) else fl.follow_state(me, other)

    return {
        "state": state,
        "target": target,
        "next": request.get_full_path(),
        "csrf_token": context.get("csrf_token"),
    }