from django.contrib.auth.models import AbstractUser
from django.contrib.auth.validators import ASCIIUsernameValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from .validators import validate_not_reserved


class User(AbstractUser):
    # ASCII only, so a look-alike such as "аlice" (Cyrillic а) can't pass as "alice"
    username_validator = ASCIIUsernameValidator()
    username = models.CharField(
        "username",
        max_length=150,
        unique=True,
        help_text="Required. 150 characters or fewer. Letters, digits and @/./+/-/_ only.",
        validators=[username_validator, validate_not_reserved],
        error_messages={"unique": "A user with that username already exists."},
    )
    # Signup requires an email (SignupForm). Accounts made in the admin may leave it blank.
    email = models.EmailField("email address", blank=True)

    class Meta:
        constraints = [
            # One account per mailbox, whatever the capitalization. Blank emails don't count.
            models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="user_email_unique_ci",
                violation_error_message="Unable to create an account with the provided information",
            ),
        ]
