#helper functions for follows, followers, requests and friends
#views and serializers call these instead of touching the follow model directly
from .models import Follow


def request_follow(actor_fqid, object_fqid):
    """
    story: follow an author
    create a follow request if none exists yet
    returns (follow, created), created is false if a row already existed
    (including a rejected one, so a denied author can't re-request)
    """
    if actor_fqid == object_fqid:
        raise ValueError("Cannot follow yourself")
    return Follow.objects.get_or_create(
        actor_fqid=actor_fqid,
        object_fqid=object_fqid,
        defaults={"state": Follow.REQUESTING},   #only used when creating
    )


def accept(actor_fqid, object_fqid):
    """
    story: approve a follower
    the followed author accepts a pending request
    returns the follow, or none if there is no pending request
    (the api turns none into a 404, as the spec requires)
    """
    follow = Follow.objects.filter(
        actor_fqid=actor_fqid, object_fqid=object_fqid, state=Follow.REQUESTING
    ).first()
    if follow:
        follow.state = Follow.ACCEPTED
        follow.save()
    return follow


def deny(actor_fqid, object_fqid):
    """
    story: deny a follower
    the followed author denies a pending request
    returns the follow, or none if there is no pending request
    """
    follow = Follow.objects.filter(
        actor_fqid=actor_fqid, object_fqid=object_fqid, state=Follow.REQUESTING
    ).first()
    if follow:
        follow.state = Follow.REJECTED
        follow.save()
    return follow


def unfollow(actor_fqid, object_fqid):
    """
    stories: unfollow, and unfriend by unfollowing
    the follower deletes their follow row, because friends are computed from
    mutual accepted follows, this also ends the friendship
    returns the number of rows deleted (0 means nothing to unfollow)
    """
    deleted, _ = Follow.objects.filter(
        actor_fqid=actor_fqid, object_fqid=object_fqid
    ).delete()
    return deleted


def is_following(actor_fqid, object_fqid):
    """true only if the follow has been accepted (pending/rejected don't count)"""
    return Follow.objects.filter(
        actor_fqid=actor_fqid, object_fqid=object_fqid, state=Follow.ACCEPTED
    ).exists()


def are_friends(a_fqid, b_fqid):
    """
    story: friends
    friends = both authors follow each other and both follows are accepted
    used for friends-only entry visibility
    """
    return is_following(a_fqid, b_fqid) and is_following(b_fqid, a_fqid)


def get_followers(author_fqid):
    """accepted follows where this author is the one being followed"""
    return Follow.objects.filter(object_fqid=author_fqid, state=Follow.ACCEPTED)


def get_following(author_fqid):
    """accepted follows where this author is the follower"""
    return Follow.objects.filter(actor_fqid=author_fqid, state=Follow.ACCEPTED)


def get_follow_requests(author_fqid):
    """story: know about follow requests, pending requests sent to this author"""
    return Follow.objects.filter(object_fqid=author_fqid, state=Follow.REQUESTING)


def get_friends(author_fqid):
    """
    followers of this author whom they also follow back
    each returned follow's actor_fqid is a friend's fqid
    """
    #fqids of everyone this author follows (accepted)
    following = get_following(author_fqid).values_list("object_fqid", flat=True)
    #keep only the followers who are also in that list
    return get_followers(author_fqid).filter(actor_fqid__in=following)

def follow_state(actor_fqid, object_fqid):
    """'none', 'requesting', 'accepted' or 'rejected' for actor -> object"""
    row = Follow.objects.filter(
        actor_fqid=actor_fqid, object_fqid=object_fqid
    ).first()
    return row.state if row else "none"
    return row.state if row else "none"
