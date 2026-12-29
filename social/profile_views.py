
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .follow_logic import get_followers, get_following
from .follow_pages import person
from .models import AuthorProfile
from .viewer_context import user_fqid


# AI Assistance
# Gemini bug-fixing 2026-11-15
# Link to chat: https://gemini.google.com/share/d/19vb1nZzkJBPk5-UhnT6WgcE3-rY0nHuw?usp=sharing
@login_required
def profile(request):
    # Get the logged-in user's unique author ID
    author_fqid = user_fqid(request.user)

    profile, _ = AuthorProfile.objects.get_or_create(user=request.user,defaults={"display_name": request.user.username,},)

    # Get accepted followers and following relationships
    follower_rows = get_followers(author_fqid).order_by("-created")
    following_rows = get_following(author_fqid).order_by("-created")

    followers = [person(row.actor_fqid) for row in follower_rows]
    following = [person(row.object_fqid) for row in following_rows]

    return render(request, "social/profile.html", {
        "profile_user": request.user,
        "profile": profile,
        "followers": followers,
        "following": following,
        "follower_count": len(followers),
        "following_count": len(following),
    })
