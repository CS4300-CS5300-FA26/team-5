from django.core.exceptions import ValidationError

# Names a player could use to pass as the site's own staff. Compared ignoring case.
RESERVED_USERNAMES = frozenset(
    {"admin", "administrator", "staff", "support", "moderator", "mod", "root", "system", "bingeandbosses"}
)


def validate_not_reserved(username):
    if username.casefold() in RESERVED_USERNAMES:
        raise ValidationError("That username is reserved.", code="reserved")
