
"""Main URL configuration for SocialHub."""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from social.auth_views import (
    register,
    SocialLoginView,
    SocialLogoutView,
)

urlpatterns = [

    path("", RedirectView.as_view(pattern_name="stream", permanent=False), name="home"),

    # Authentication
    path("register/", register, name="register"),
    path("login/", SocialLoginView.as_view(), name="login"),
    path("logout/", SocialLogoutView.as_view(), name="logout"),

    # Django Admin
    path("admin/", admin.site.urls),

    # Following/Friends API
    path("api/", include("social.follow_urls")),

    # Following/Friends pages
    path("friends/", include("social.follow_page_urls")),

    # SocialHub pages and API
    path("", include("social.urls")),

    # Feed
    path("feed/", include("feed.urls")),
]
