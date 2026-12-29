"""Follow data and visibility integration

  follow_logic.py  stores follows as full URL ids (actor_fqid / object_fqid)
  visibility.py    decides access using local author primary keys

"""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q

from . import follow_logic, identity
from .models import Entry
from .visibility import ViewerContext, can_view_entry

V = Entry.Visibility

# AI Assistance
# Gemini suggested function 2026-10-30
# Link to chat: https://gemini.google.com/share/d/1L3mJww7sMqKuB6Lrkop2kfWiX4qZL9RJ?usp=sharing
def _local_pks(fqids):
    """ Translating url ids to primary keys of the correct type
    EG: the serial in a URL is the string "3", but
    Entry.author_id is the integer 3, and "3" in {3} is False
    """
    prefix = identity.author_fqid_from_serial("")
    pk_field = get_user_model()._meta.pk
    pks = set()
    for fqid in fqids:
        if not fqid.startswith(prefix):
            continue  # another node's author
        try:
            pks.add(pk_field.to_python(fqid[len(prefix):].strip("/")))
        except (ValidationError, ValueError):
            continue
    return pks


# AI Assistance
# Gemini suggested function 2026-10-30
# Link to chat: https://gemini.google.com/share/d/1L3mJww7sMqKuB6Lrkop2kfWiX4qZL9RJ?usp=sharing
def viewer_context(user):
    """Who is looking, and which approved follows they have."""
    if not user.is_authenticated:
        return ViewerContext()
    me = identity.author_api_url(user)
    following = follow_logic.get_following(me).values_list("object_fqid", flat=True)
    followers = follow_logic.get_followers(me).values_list("actor_fqid", flat=True)
    return ViewerContext.build(
        author_id=user.pk,
        following_ids=_local_pks(following),
        follower_ids=_local_pks(followers),
    )


# AI Assistance
# Gemini suggested function 2026-10-30
# Link to chat: https://gemini.google.com/share/d/1L3mJww7sMqKuB6Lrkop2kfWiX4qZL9RJ?usp=sharing
def can_open_entry(user, entry):
    """May `user` open this entry through its link (detail page, API, image)?"""
    return can_view_entry(
        author_id=entry.author_id,
        visibility=entry.visibility,
        viewer=viewer_context(user),
        via_direct_link=True,  # opening by link: unlisted is open to anyone
    )


# AI Assistance
# Gemini suggested function 2026-10-30
# Link to chat: https://gemini.google.com/share/d/1L3mJww7sMqKuB6Lrkop2kfWiX4qZL9RJ?usp=sharing
def visible_entries_for(user, author):
    """Entries by `author` that should be LISTED for `user`, newest first.
    """
    entries = Entry.objects.exclude(visibility=V.DELETED).filter(author=author)
    ctx = viewer_context(user)
    if ctx.author_id == author.pk:
        return entries
    allowed = [V.PUBLIC]
    if ctx.is_friend(author.pk):
        allowed += [V.UNLISTED, V.FRIENDS]
    elif ctx.follows(author.pk):
        allowed.append(V.UNLISTED)
    return entries.filter(visibility__in=allowed)

# Source from freecodecamp.org and django documentation
# Author Udemezue John 2026-11-15
# Link to source: https://www.freecodecamp.org/news/what-is-q-in-django-and-why-its-super-useful/
# Link to source: https://docs.djangoproject.com/en/6.1/topics/db/queries/
# AI Assistance
# Gemini generation 2026-11-14
# Link to chat: https://gemini.google.com/share/d/184MMcEsurFkssrXqK9KS58Tf-StiVeCL?usp=sharing
def stream_entries_for(author):
    """Entries will appear in author's stream, ordered by date"""
    context = viewer_context(author)
    friend_ids = context.following_ids & context.follower_ids
    
    # 'query' represents an sql search, will check for all posts that fit in required context for 
    # public, unlisted and friends-only posts
    query = (
            Q(author=author)
            | Q(visibility=V.PUBLIC)
            | Q(visibility=V.UNLISTED, author_id__in=context.following_ids)
            | Q(visibility=V.FRIENDS, author_id__in=friend_ids))

    return (
            Entry.objects.exclude(visibility=V.DELETED)
            .filter(query)
            .select_related("author")
            .distinct()
            .order_by("-published"))
