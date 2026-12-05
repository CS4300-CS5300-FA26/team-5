from django.urls import path
from django.contrib.auth import views as auth_view
from . import views
from .forms import LoginForm, StyledPasswordResetForm, StyledSetPasswordForm

urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("login/", auth_view.LoginView.as_view(authentication_form=LoginForm), name="login"),
    path("logout/", auth_view.LogoutView.as_view(), name="logout"),
    path(
        "password_reset/",
        auth_view.PasswordResetView.as_view(form_class=StyledPasswordResetForm),
        name="password_reset",
    ),
    path("password_reset/done/", auth_view.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path(
        "reset/<uidb64>/<token>/",
        auth_view.PasswordResetConfirmView.as_view(form_class=StyledSetPasswordForm),
        name="password_reset_confirm",
    ),
    path("reset/done/", auth_view.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
]
