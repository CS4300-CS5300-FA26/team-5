from django.shortcuts import render, redirect
from django.contrib.auth import login
from games.limits import over_limit, too_many_requests

from .forms import SignupForm, LoginForm

# Signup attempts a visitor can make a minute. Each one says whether a username is taken.
SIGNUPS_PER_MINUTE = 10


# Create your views here.
def signup(request):
    # Source: https://www.pythontutorial.net/django-tutorial/django-registration/
    if request.method != "POST":
        form = SignupForm()
    else:
        if over_limit(request, "signup", SIGNUPS_PER_MINUTE):
            return too_many_requests(request)
        form = SignupForm(request.POST)
        """
        If the form is valid, save the user in database + hash user password
        """
        if form.is_valid():
            user = form.save()

            # Login as user (preventing annoying retyping)
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("library")
    return render(request, "registration/signup.html", {"form": form})


def axes_lockout(request, response, credentials, *args, **kwargs):
    """
    Display the styled login page when axes locks a user out
    """
    form = LoginForm(request=request, data=request.POST or None)

    form.is_valid()

    form.add_error(None, "Account Locked: too many login attempts. Please try again later")

    return render(request, "registration/login.html", {"form": form, "next": request.POST.get("next", "")}, status=429)
