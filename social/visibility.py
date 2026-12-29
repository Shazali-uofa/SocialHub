"""Phase 1 visibility policy for entries and entry images.

NOTE: Pending requests do not count for followed list.

how it all works:

1. User requests a Post or stream(feed)
2. ViewerContext gets build with all the info
3. Checks for Visibility Permissions
4. Returns only authorized content for current viewer
5. Only permitted entries are shown

"""

from __future__ import annotations

from dataclasses import dataclass #stores data
from enum import Enum
from typing import Any, Iterable



#Public - everyone
#unlisted - followers and people with direct access to link
#friends - only mutual connections
class Visibility(str, Enum):
    PUBLIC = "PUBLIC"
    UNLISTED = "UNLISTED"
    FRIENDS = "FRIENDS"


#Choices used by Django to register in Database
VISIBILITY_CHOICES = (
    (Visibility.PUBLIC.value, "Public"),
    (Visibility.UNLISTED.value, "Unlisted"),
    (Visibility.FRIENDS.value, "Friends only"),
)


@dataclass(frozen=True)


class ViewerContext:
    """Approved local follow relations for one viewer.

    following_ids: authors this current viewer follows
    follower_ids: authors who follow this current viewer
    frozenset prevents immutation and duplication of IDs
    """

    author_id: Any = None
    following_ids: frozenset = frozenset()
    follower_ids: frozenset = frozenset()
    is_node_admin: bool = False

    #operates on the class method and bulds a ViewerContext object with all info
    @classmethod
    def build(
        cls,
        author_id=None,
        following_ids: Iterable = (),
        follower_ids: Iterable = (),
        is_node_admin: bool = False,
    ):
        return cls(
            author_id=author_id,
            following_ids=frozenset(following_ids),
            follower_ids=frozenset(follower_ids),
            is_node_admin=is_node_admin,
        )

    #checks if the current viwer follows the author and treats the relationship based on it.
    def follows(self, other_author_id) -> bool:
        return other_author_id is not None and other_author_id in self.following_ids

    #checks if both follow eachother and treats the relationship based on it.
    def is_friend(self, other_author_id) -> bool:
        return (other_author_id is not None
                and other_author_id in self.following_ids
                and other_author_id in self.follower_ids)


#enum is used to approve formatted text/value and convert it into a consistent format
def normalize_visibility(value) -> Visibility:
    """Accept enum or case-insensitive API values; reject unknown values."""
    if isinstance(value, Visibility):
        return value
    if not isinstance(value, str):
        raise ValueError("Visibility must be PUBLIC, UNLISTED, or FRIENDS")
    try:
        return Visibility(value.strip().upper()) #remove space and conver to UPPER
    except ValueError as exc:
        raise ValueError("Visibility must be PUBLIC, UNLISTED, or FRIENDS") from exc

#Determines if the current viewer is allowed to access an entry(post)
def can_view_entry(
    *, author_id, visibility, viewer: ViewerContext,
    deleted: bool = False, via_direct_link: bool = False,
    ) -> bool:
    
    """Decide whether a user can open an entry (or its image).

    Direct-link access to UNLISTED entries is permitted for everyone. A
    FRIENDS entry never becomes public because its URL is known.
    Node admins can inspect deleted entries(posts); ordinary authors cannot.
    """
    is_deleted = deleted or (
        isinstance(visibility, str) and visibility.strip().upper() == "DELETED"
    )
    if is_deleted:
        return viewer.is_node_admin  # only admins can see deleted posts

    if viewer.is_node_admin or (viewer.author_id is not None and author_id is not None and viewer.author_id == author_id):
        return True #only admin and the creator can see non-deleted posts
                    #this also prevents anonymous user from being recognized as a entry(post) owner
    audience = normalize_visibility(visibility)
    if audience is Visibility.PUBLIC: #everyone can view it
        return True
    if audience is Visibility.UNLISTED: #follwers and with link can view it
        return via_direct_link or viewer.follows(author_id)
    return viewer.is_friend(author_id) #only mutuals can access it

#decides whether the current viewer or app user gets to see your post on their feed.
def can_appear_in_stream(
    *, author_id, visibility, viewer: ViewerContext, deleted: bool = False,
) -> bool:
    """A stream must not expose an unlisted entry to a non-follower."""
    return can_view_entry(
        author_id=author_id,
        visibility=visibility,
        viewer=viewer,
        deleted=deleted,
        via_direct_link=False, #your link cannot be on someone's feed
    )

#if current viewer can see the images posted even if they guess or copy url
def can_view_image(*, entry, viewer: ViewerContext) -> bool:
    """Image access uses exactly the same authorization as its parent entry.

    Use in the image-serving view, not only in HTML templates.
    """
    return can_view_entry(
        author_id=entry.author_id,
        visibility=entry.visibility,
        viewer=viewer,
        deleted=entry.is_deleted,
        via_direct_link=True,
    )

#filters a Django database query so that only the appropriate posts appear
def stream_queryset(queryset, viewer: ViewerContext, *,
                    author_field="author_id", visibility_field="visibility",
                    deleted_field="is_deleted"):
    
    """
    Relation IDs must be real local Author PKs.
    """

    
    #allows us to combine conditions using logical operators
    #easier to search author's posts
    from django.db.models import Q 

    def audience_q(value):
        return Q(**{visibility_field: value}) #visibility filter

    def authors_q(ids):
        return Q(**{f"{author_field}__in": list(ids)}) #posts filter with specific authors

    
    #Admin is allowed to view all changes and visibility categories
    if viewer.is_node_admin:
        # Admin moderation is separate from normal stream: hide deleted here.
        conditions = Q()
    else:
        conditions = audience_q(Visibility.PUBLIC.value) #viewer can see public posts
        if viewer.author_id is not None:
            conditions |= Q(**{author_field: viewer.author_id}) #view public OR own posts
        if viewer.following_ids:
            conditions |= (audience_q(Visibility.UNLISTED.value)
                           & authors_q(viewer.following_ids)) #unlisted AND author I follow
        friends = viewer.following_ids & viewer.follower_ids #checks if both follow eachother
        if friends:
            conditions |= (audience_q(Visibility.FRIENDS.value)
                           & authors_q(friends)) #friends-only

    return queryset.filter(conditions, **{deleted_field: False}).distinct()
    # -> excludes deleted posts
    # -> removes duplicate rows in search field
    # -> sends the combined conditions to Django's database query system

#Filters the posts according to the visibility
#sorts with date_field for newest first
def ordered_stream(queryset, viewer: ViewerContext, *,
                   date_field="published_at", **fields):
    """Stream visible entries, newest first."""
    return stream_queryset(queryset, viewer, **fields).order_by(f"-{date_field}") # '-' means descending
    return stream_queryset(queryset, viewer, **fields).order_by(f"-{date_field}") # '-' means descending
