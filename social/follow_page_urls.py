from django.urls import path

from . import follow_pages as v

app_name = "friends"

urlpatterns = [
    path("", v.friends_following, name="list"),
    path("follow/<str:pk>/", v.follow, name="follow"),
    path("unfollow/<str:pk>/", v.unfollow, name="unfollow"),
    path("approve/<str:pk>/", v.approve, name="approve"),
    path("deny/<str:pk>/", v.deny, name="deny"),
    path("follow-remote/", v.follow_remote, name="follow_remote"),
    path("respond-remote/", v.respond_remote_follow, name="respond_remote"),
    path("unfollow-remote/", v.unfollow_remote, name="unfollow_remote"),
]