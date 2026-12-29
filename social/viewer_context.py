from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from . import follow_logic as fl
from .identity import author_serial
from .visibility import ViewerContext


def user_fqid(user):
    #full url id of a local user
    return f"{settings.NODE_URL.rstrip('/')}/api/authors/{author_serial(user)}"


def local_pk(fqid):
    #pk of the local user an fqid points to, or None for remote or unknown authors
    prefix = f"{settings.NODE_URL.rstrip('/')}/api/authors/"
    if not fqid.startswith(prefix):
        return None
    try:
        #to_python turns the "3" in the url into the pk type the model uses (an int)
        return get_user_model()._meta.pk.to_python(author_serial(fqid))
    except ValidationError:
        return None


def build_viewer_context(user):
    #anonymous visitors only get public entries
    if user is None or not user.is_authenticated:
        return ViewerContext.build()

    me = user_fqid(user)
    following = {local_pk(f.object_fqid) for f in fl.get_following(me)}
    followers = {local_pk(f.actor_fqid) for f in fl.get_followers(me)}
    #remote authors have no local pk yet, so they are left out for now
    following.discard(None)
    followers.discard(None)

    return ViewerContext.build(
        author_id=user.pk,
        following_ids=following,
        follower_ids=followers,
    )