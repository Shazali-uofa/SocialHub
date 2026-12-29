from django.urls import path
from . import views

urlpatterns = [
    # Main feed
    path("", views.stream, name="stream"),

    # Remote post detail
    path(
        "remote/<int:item_id>/",
        views.remote_detail,
        name="remote_detail",
    ),

    # Like remote post
    path(
        "remote/<int:item_id>/like/",
        views.remote_like,
        name="remote_like",
    ),

    # Comment on remote post
    path(
        "remote/<int:item_id>/comment/",
        views.remote_comment,
        name="remote_comment",
    ),

    # Like remote comment
    path(
        "remote/<int:item_id>/comments/like/",
        views.remote_comment_like,
        name="remote_comment_like",
    ),
]