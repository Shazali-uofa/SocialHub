from django.urls import path, re_path
from . import follow_views as v
from .inbox_views import author_inbox

urlpatterns = [
    re_path(r"^authors/(?P<serial>[^/]+)/following/?$", v.following_list),
    path("authors/<str:serial>/following/<path:foreign_fqid>", v.following_detail),
    re_path(r"^authors/(?P<serial>[^/]+)/followers/?$", v.followers_list),
    path("authors/<str:serial>/followers/<path:foreign_fqid>", v.followers_detail),
    re_path(r"^authors/(?P<serial>[^/]+)/follow_requests/?$", v.follow_requests),
    re_path(
        r"^authors/(?P<serial>[^/]+)/inbox/?$",
        author_inbox,
        name="author_inbox",
    ),
]
