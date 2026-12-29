
"""Public account registration, login and logout endpoints."""

from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from .auth_forms import RegisterForm


def register(request):
    if request.user.is_authenticated:
        return redirect("stream")

    if request.method == "POST":
        form = RegisterForm(request.POST)

        if form.is_valid():
            # Create the account but require admin approval
            user = form.save(commit=False)
            user.is_active = False
            user.save()

            # Do not log in until admin approves the account
            return render(
                request,
                "social/registration_pending.html",
            )
    else:
        form = RegisterForm()

    return render(request, "social/register.html", {"form": form})


class SocialLoginView(LoginView):
    template_name = "login.html"
    redirect_authenticated_user = True
    next_page = reverse_lazy("stream")


class SocialLogoutView(LogoutView):
    next_page = reverse_lazy("login")
