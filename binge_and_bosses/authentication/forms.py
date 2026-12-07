from django.contrib.auth.forms import UserCreationForm, AuthenticationForm, PasswordResetForm, SetPasswordForm
from .models import User
from threading import Thread
from django import forms

class StyledForm:
    """
    Adds bootstrap's form-control to each field for <input> styles
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Add bootstrap class to each widget
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class SignupForm(StyledForm, UserCreationForm):
    """
    Registration Form for users. By default, the UserCreationForm handles important
    security stuff such as password checking and running Django's validators
    """
    email = forms.EmailField(
        required = True,
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    class Meta(UserCreationForm.Meta):
        model = User

        # NOTE: the password fields are handled automatically by UserCreationForm so dont worry
        fields = ("username", "email")

    def _post_clean(self):
        super()._post_clean()

        duplicate = False

        for field in ("username", "email"):
            errors = self.errors.as_data().get(field, [])

            if any(error.code == "unique" for error in errors):
                duplicate = True
                self.errors.pop(field)

                for error in errors:
                    if error.code != "unique":
                        self.add_error(field, error)
        if duplicate:
            # Use one form-level error so its location cannot reveal the taken field.
            self.add_error(
                None, ("Unable to create an account with the provided information")
            )

    def clean_email(self):
        email = self.cleaned_data["email"].strip()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "Unable to create an account with the provided information",
                code="unique"
            )
        return email


class LoginForm(StyledForm, AuthenticationForm):
    """
    Login form for users. The same error is shown for a wrong password and an
    unregistered username, so it doesn't reveal which usernames are registered
    """

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Invalid username or password.",
    }


def send_in_background(func, *args, **kwargs):
    """
    Runs func in a new thread so requests doesnt wait on SMTP
    """
    Thread(target=func, args=args, kwargs=kwargs, daemon=True).start()


class StyledPasswordResetForm(StyledForm, PasswordResetForm):
    """
    Email entry form for requesting a password reset link
    """

    def send_mail(self, *args, **kwargs):
        """
        Email entry form for requesting a password reset link. The email is sent in the
        background so no registered email answers as fast as an unknown one
        """
        send_in_background(super().send_mail, *args, **kwargs)


class StyledSetPasswordForm(StyledForm, SetPasswordForm):
    """
    New password form shown after clicking the emailed link
    """
