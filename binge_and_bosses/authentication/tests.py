from django.test import TestCase, override_settings
from django.db import IntegrityError, transaction
from django.contrib.auth import get_user_model
from django.urls import reverse
import re
from unittest import mock
from django.core import mail
from datetime import datetime, timedelta
from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from axes.models import AccessAttempt
from django.contrib.auth.models import AbstractUser

from .views import SIGNUPS_PER_MINUTE


# Create your tests here.
class SignupTests(TestCase):
    """
    Test for the registration functionality
    """

    duplicate_message = "Unable to create an account with the provided information"

    def setUp(self):
        self.User = get_user_model()
        self.url = reverse("signup")

        self.valid_registration_details = {
            "username": "test_user",
            "email": "test_user@example.com",
            "password1": "SuperSecur302984357880347fgshjfjshdfs",
            "password2": "SuperSecur302984357880347fgshjfjshdfs",
        }

    def signup(self, **overrides):
        """
        Submit a signup request, allowing individual fields to be overwritten
        without rebuilding the entire form
        """
        data = {**self.valid_registration_details, **overrides}
        return self.client.post(self.url, data)

    def create_user(self, username="existing_user", email="existing@example.com"):
        """
        Create a user for duplicate-registration tests
        """
        return self.User.objects.create_user(username=username, email=email, password="ExistingSecureP@ssword123")

    def assert_duplicate_error(self, response):
        """
        Verify the duplicate account errors use the same generic message
        """
        self.assertContains(response, self.duplicate_message, count=1)
        self.assertEqual(response.context["form"].errors, {"__all__": [self.duplicate_message]})

    def assert_signup_rejected(self, response, expected_user_count=0):
        """
        Verify that a signup attempt was rejected and did not authenticate
        the client or create an account
        """
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.User.objects.count(), expected_user_count)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_signup_page_200(self):
        """
        Test that the signup page loads
        """
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/signup.html")

    def test_successful_signup(self):
        """
        Test that valid registration details create a user
        """
        self.signup()

        self.assertTrue(self.User.objects.filter(username="test_user").exists())

    def test_successful_signup_redirect(self):
        """
        Test that successful registration redirects to the library
        """
        response = self.signup()

        self.assertRedirects(
            response,
            reverse("library"),
            fetch_redirect_response=False,
        )

    def test_successful_login_after_signup(self):
        """
        Test that a newly registered user is automatically logged in.
        """
        self.signup()

        user = self.User.objects.get(username="test_user")

        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_unique_usernames(self):
        """
        Test that duplicate usernames are rejected
        """
        self.create_user(username="test_user")

        response = self.signup()

        self.assert_signup_rejected(response, expected_user_count=1)
        self.assert_duplicate_error(response)

    def test_unique_email(self):
        """
        Test that duplicate emails are rejected
        """
        self.create_user(email="test_user@example.com")

        response = self.signup()

        self.assert_signup_rejected(response, expected_user_count=1)
        self.assert_duplicate_error(response)

    def test_email_unique_is_case_insensitive(self):
        """
        Test that email addresses with different capitalizations are
        treated as duplicates
        """
        self.create_user(email="test_user@example.com")
        response = self.signup(email="TEST_USER@EXAMPLE.COM")

        self.assert_signup_rejected(response, expected_user_count=1)
        self.assert_duplicate_error(response)

    def test_duplicate_signup_errors_are_identical(self):
        """
        Test that duplicate usernames and emails produce the same generic error message
        """
        existing_user = self.create_user(username="existing_user", email="taken@example.com")

        duplicate_scenarios = [
            # Duplicate username
            {"username": existing_user.username},
            # Duplicate username with different capitalization
            {"username": existing_user.username.upper()},
            # Duplicate email address
            {"email": existing_user.email},
            # Duplicate email with different capitalization
            {"email": existing_user.email.upper()},
        ]

        for overrides in duplicate_scenarios:
            with self.subTest(overrides=overrides):
                response = self.signup(**overrides)

                self.assert_signup_rejected(response, expected_user_count=1)

                self.assert_duplicate_error(response)

    def test_email_is_required(self):
        """
        Test that an email address is required for signup
        """
        response = self.signup(email="")

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(self.User.objects.count(), 0)

    def test_invalid_email_is_rejected(self):
        """
        Test that an email address in the incorrect format gets rejected
        """
        response = self.signup(email="not-an-email")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].errors["email"], ["Enter a valid email address."])
        self.assertEqual(self.User.objects.count(), 0)

    def test_mismatched_passwords_rejected(self):
        """
        Test that 2 mismatched passwords prevent signup
        """
        response = self.signup(password2="DifferentPassword123!")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.User.objects.count(), 0)
        self.assertIn("password2", response.context["form"].errors)

    def test_password_requirements(self):
        """
        Test that passwords not meeting the requirements are rejected
        """
        response = self.signup(password1="password", password2="password")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.User.objects.count(), 0)
        self.assertEqual(response.context["form"].errors["password2"], ["This password is too common."])

    def test_password_was_hashed(self):
        """
        Test that passwords are stored as hashes rather than plaintext
        """
        self.signup()

        user = self.User.objects.get(username="test_user")

        self.assertNotEqual(
            user.password,
            self.valid_registration_details["password1"],
        )
        self.assertTrue(user.check_password(self.valid_registration_details["password1"]))

    def test_missing_fields_reject(self):
        """
        Test that submitting an empty form does not create a user
        """
        response = self.client.post(self.url, {})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.User.objects.count(), 0)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_duplicate_username_preserves_other_validation_errors(self):
        """
        Test that dulicate account errors do not prevent
        other field validation errors from being reported
        """
        self.create_user(username="test_user", email="taken@example.com")

        response = self.signup(email="not-an-email", password1="sh0rt!", password2="sh0rt!")

        errors = response.context["form"].errors

        self.assertEqual(response.status_code, 200)
        self.assertIn("__all__", errors)
        self.assertIn("email", errors)
        self.assertIn("password2", errors)
        self.assertEqual(self.User.objects.count(), 1)


class LoginTests(TestCase):
    """
    Tests for the login functionality
    """

    def setUp(self):
        self.url = reverse("login")
        self.user = get_user_model().objects.create_user(
            username="user_a", email="usera@example.com", password="TesTINGp#ass0r0d"
        )

    def test_login_page_200(self):
        """
        Test that the login page resolves and is the login page template
        """
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/login.html")

    def test_login_correct_creds(self):
        """
        Test a login with correct credentials
        """
        response = self.client.post(self.url, {"username": "user_a", "password": "TesTINGp#ass0r0d"})

        # Check that we redirect back to user's library
        self.assertRedirects(response, "/library/", fetch_redirect_response=False)

        # Ensure that the session holds this user's ID
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_incorrect_pass(self):
        """
        Test that the login does not log a user in when inputting the wrong password
        """
        response = self.client.post(self.url, {"username": "user_a", "password": "a_wrong_pass!"})

        # Check that the login did not redirect but re-rendered
        self.assertEqual(response.status_code, 200)

        # Check the ID
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_with_unregistered_user(self):
        """
        Test that putting an unregistered username does not log the user in
        """
        response = self.client.post(self.url, {"username": "unknown", "password": "TesTINGp#ass0r0d"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_error_does_not_reveal_registered_username(self):
        """
        Test that a wrong password and an unregistered username show the same error,
        so the message doesn't reveal whether a username is registered
        """
        wrong_password = self.client.post(self.url, {"username": "user_a", "password": "a_wrong_pass!"})
        unregistered = self.client.post(self.url, {"username": "unknown", "password": "TesTINGp#ass0r0d"})

        self.assertContains(wrong_password, "Invalid username or password.")
        self.assertContains(unregistered, "Invalid username or password.")


class LogoutTest(TestCase):
    def test_logout_clears_session(self):
        """
        Test that when you logout, you are *really* logged out
        """
        user = get_user_model().objects.create_user(username="user_a", password="CutMyLif3IntoP@sswords")
        self.client.force_login(user)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_library_redirects_anon_user(self):
        """
        Test that we cannot simply access library page as an unauthenticated user
        and it redirects to the login page
        """
        response = self.client.get(reverse("library"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('library')}", fetch_redirect_response=False)


LOCMEM_MAIL = {
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "MAILERS": {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}},
}


def send_now(func, *args, **kwargs):
    func(*args, **kwargs)


@override_settings(**LOCMEM_MAIL)
@mock.patch("authentication.forms.send_in_background", send_now)
class PasswordResetTests(TestCase):
    """
    Tests for the email password reset flow
    """

    old_password = "OldPass0wqord!xy32"
    new_password = "NewSecureP@$$0rd9284828109#$99202013"
    email = "reset@example.com"

    def setUp(self):
        self.url = reverse("password_reset")
        self.user = get_user_model().objects.create_user(
            username="reset_user", email=self.email, password=self.old_password
        )

    def _request_reset(self, email="reset@example.com"):
        return self.client.post(self.url, {"email": email})

    def _emailed_path(self):
        """
        Pull the path of the reset link out of the sent email
        """
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"https?://[^/\s]+(/accounts/reset/\S+)", mail.outbox[0].body)
        self.assertIsNotNone(match, "No reset link found in email body")
        return match.group(1)

    def _open_link(self):
        """
        Visit the emailed link. Django will redirect to a set-password URL that is used
        for the form
        """
        response = self.client.get(self._emailed_path())
        self.assertEqual(response.status_code, 302)
        return response.url

    # Request Page

    def test_reset_page_is_200(self):
        """
        Test that the reset page is reachable and that the correct form is used
        """
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/password_reset_form.html")

    def test_login_page_links_to_reset_page(self):
        """
        Test that the login page contains the reset page
        """
        response = self.client.get(reverse("login"))
        self.assertContains(response, self.url)

    def test_reset_for_known_email_sends_email(self):
        """
        Test that when an email is registered, 1 email gets sent when requested
        """
        response = self._request_reset()
        self.assertRedirects(response, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.email])

    def test_done_page_uses_correct_template(self):
        """
        Test that the template used for password_reset_done is the correct template
        """
        response = self.client.get(reverse("password_reset_done"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/password_reset_done.html")

    def test_reset_for_unknown_email_sends_nothing(self):
        """
        Test that when an email is not registered, when requesting an email change, no email will appear
        """
        response = self._request_reset("nobody@email.com")
        self.assertRedirects(response, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)

    def test_known_and_unknown_email_responses_are_the_same(self):
        """
        Ensure response does not reveal whether an email is registered
        """
        known = self._request_reset(self.email)
        unknown = self._request_reset("nobody@email.com")
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.url, unknown.url)

    def test_reset_email_matches_case_insentivity(self):
        """
        Test that when entering a valid email but with mixed caps, the email still sends
        """
        self._request_reset("RESET@Example.com")
        self.assertEqual(len(mail.outbox), 1)

    def test_inactive_user_gets_no_mail(self):
        """
        Test that inactive users do not get an email link
        """
        self.user.is_active = False
        self.user.save()
        self._request_reset()
        self.assertEqual(len(mail.outbox), 0)

    def test_blank_email_is_rejected(self):
        response = self._request_reset("")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_email_is_rejected(self):
        """
        Test that when entering an invalid email, an email is not sent out
        """
        response = self._request_reset("definitly-not-an-email")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    # Email Content Tests

    def test_email_contents(self):
        """
        Validate the contents of the email include the correct subject and the email link
        """
        self._request_reset()
        message = mail.outbox[0]
        self.assertEqual(message.subject, "Reset your Binge and Bosses Password")
        self.assertNotIn("\n", message.subject)
        self.assertIn("reset_user", message.body)
        self.assertRegex(message.body, r"https?://\S+/accounts/reset/\S+")

    def test_email_does_not_leak_credentials(self):
        """
        Test that the old password is not in the email being sent
        """
        self._request_reset()
        self.assertNotIn(self.old_password, mail.outbox[0].body)

    # Confirm page and behavior

    def test_valid_link_shows_form(self):
        self._request_reset()
        response = self.client.get(self._emailed_path(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/password_reset_confirm.html")
        self.assertTrue(response.context["validlink"])

    def test_full_reset_flow_changes_password(self):
        """
        Test that changing the password works in the backend
        """
        self._request_reset()
        set_url = self._open_link()
        response = self.client.post(
            set_url,
            {
                "new_password1": self.new_password,
                "new_password2": self.new_password,
            },
        )
        self.assertRedirects(response, reverse("password_reset_complete"), fetch_redirect_response=False)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertFalse(self.user.check_password(self.old_password))

    def test_can_login_with_new_password_only(self):
        self._request_reset()
        set_url = self._open_link()
        self.client.post(
            set_url,
            {
                "new_password1": self.new_password,
                "new_password2": self.new_password,
            },
        )

        old = self.client.post(reverse("login"), {"username": "reset_user", "password": self.old_password})
        self.assertEqual(old.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        new = self.client.post(reverse("login"), {"username": "reset_user", "password": self.new_password})
        self.assertEqual(new.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_complete_page_uses_template(self):
        response = self.client.get(reverse("password_reset_complete"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/password_reset_complete.html")

    def test_link_is_single_use(self):
        self._request_reset()
        path = self._emailed_path()
        set_url = self.client.get(path).url
        self.client.post(
            set_url,
            {
                "new_password1": self.new_password,
                "new_password2": self.new_password,
            },
        )

        self.client.logout()
        self.client.cookies.clear()
        response = self.client.get(path, follow=True)
        self.assertFalse(response.context["validlink"])
        self.assertContains(response, "Link Expired")

    def test_tampered_token_gets_rejected(self):
        self._request_reset()
        path = self._emailed_path()
        bad_path = path.rstrip("/")[:-4] + "xxxx/"
        response = self.client.get(bad_path, follow=True)
        self.assertFalse(response.context["validlink"])
        self.assertContains(response, "Link Expired")

    def test_garbage_link_is_rejected(self):
        response = self.client.get("/accounts/reset/zzzz/not-a-real-token/", follow=True)
        self.assertFalse(response.context["validlink"])

    def test_expired_link_is_rejected(self):
        """
        Test that a link older than the timeout must not work
        """
        self._request_reset()
        path = self._emailed_path()

        future = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
        with mock.patch.object(PasswordResetTokenGenerator, "_now", return_value=future):
            response = self.client.get(path, follow=True)
        self.assertFalse(response.context["validlink"])

    def test_old_link_dies_after_password_change(self):
        """
        Ensure that after you change the password with the link, the link is invalid
        """
        self._request_reset()
        path = self._emailed_path()
        self.user.set_password("aslkdjflaksdjflkasjeroj90234$$$")
        self.user.save()
        response = self.client.get(path, follow=True)
        self.assertFalse(response.context["validlink"])

    def test_mismatched_new_passwords_fail(self):
        self._request_reset()
        set_url = self._open_link()
        response = self.client.post(
            set_url, {"new_password1": self.new_password, "new_password2": self.new_password + "differentpassword"}
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.old_password))

    def test_weak_new_password_fails(self):
        self._request_reset()
        set_url = self._open_link()
        response = self.client.post(set_url, {"new_password1": "password", "new_password2": "password"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This password is too common.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.old_password))


@override_settings(
    AXES_FAILURE_LIMIT=3,
    AXES_COOLOFF_TIME=0.15,
    AXES_LOCKOUT_PARAMETERS=["username"],
    AXES_RESET_ON_SUCCESS=True,
    AXES_HTTP_RESPONSE_CODE=429,
)
class AxesTests(TestCase):
    def setUp(self):
        self.url = reverse("login")
        self.username = "user_a"
        self.password = "TesterP@SSw0RD"
        self.failure_limit = 3
        self.user = get_user_model().objects.create_user(
            username=self.username,
            email="usera@example.com",
            password=self.password,
        )

        # Clear Axes in between tests
        AccessAttempt.objects.all().delete()

    def test_failed_login_is_recorded(self):
        """
        Test that when a user enters an incorrect password, it is recorded
        """
        self.client.post(self.url, {"username": self.username, "password": "incorrectP2sswordssssss!"})

        self.assertTrue(AccessAttempt.objects.filter(username=self.username))

    def test_account_locks_after_threshold_exceeded(self):
        """
        Test that repeated failed login attempts results in an account logout
        """
        for _ in range(self.failure_limit):
            self.client.post(self.url, {"username": self.user, "password": "WrongP#SsS903802934s"})

        # Test that correct credentials are rejected (threshold exceeded)
        response = self.client.post(self.url, {"username": self.username, "password": self.password})

        self.assertEqual(response.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_successful_login_resets_failed_attempts(self):
        """
        Test that a successful login resets the recorded failures
        """
        self.client.post(self.url, {"username": self.username, "password": "WrongP@$$W0rd!"})

        self.assertTrue(AccessAttempt.objects.filter(username=self.username).exists())

        self.client.post(self.url, {"username": self.username, "password": self.password})

        self.assertFalse(AccessAttempt.objects.filter(username=self.username).exists())

    def test_lockout_does_not_affect_other_users(self):
        """
        Test that when an account is locked out, other users can still login
        """
        user_b_username = "user_b"
        user_b_password = "AnotherP@$$word3634252341234"

        get_user_model().objects.create_user(
            username=user_b_username, email="userb@example.com", password=user_b_password
        )

        for _ in range(self.failure_limit):
            self.client.post(self.url, {"username": self.user, "password": "Wr09ngnasoidfuj93"})

        response = self.client.post(self.url, {"username": user_b_username, "password": user_b_password})

        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_lockout_message_appears_on_login_page(self):
        """
        Test that the login page displays a lockout message after too many attempts
        """
        for _ in range(self.failure_limit):
            self.client.post(self.url, {"username": self.username, "password": "iasjdrqw094820934"})

        response = self.client.post(self.url, {"username": self.username, "password": self.password})

        self.assertEqual(response.status_code, 429)

        self.assertTemplateUsed(response, "registration/login.html")

        self.assertContains(
            response, "Account Locked: too many login attempts. Please try again later", status_code=429
        )


LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


class AccountIdentityTests(TestCase):
    """
    Usernames and emails can't be used to pass as another player (security report F4)
    """

    def setUp(self):
        self.User = get_user_model()

    def signup(self, username, email="new_player@example.com"):
        password = "SuperSecur302984357880347fgshjfjshdfs"
        data = {"username": username, "email": email, "password1": password, "password2": password}
        return self.client.post(reverse("signup"), data)

    def test_signup_rejects_look_alike_usernames(self):
        """
        Cyrillic "а" and dotless "ı" look like Latin letters, so "аlice" could pass as "alice"
        """
        for username in ("аlice", "alıce"):
            with self.subTest(username=username):
                response = self.signup(username)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors["username"])
                self.assertFalse(self.User.objects.exists())

    def test_signup_rejects_reserved_usernames(self):
        for username in ("admin", "Staff", "SUPPORT", "moderator", "bingeandbosses"):
            with self.subTest(username=username):
                response = self.signup(username)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors["username"])
                self.assertFalse(self.User.objects.exists())

    def test_database_rejects_case_variant_email(self):
        """
        The database itself refuses a second account on the same mailbox, so admin-created users and
        two signups racing each other can't get one past the signup form
        """
        self.User.objects.create_user(username="alice", email="alice@example.com")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.User.objects.create_user(username="dupmail", email="Alice@Example.com")

    def test_accounts_without_email_do_not_collide(self):
        """
        Email is optional for accounts made in the admin, and a blank email isn't a mailbox
        """
        self.User.objects.create_user(username="first", email="")
        self.User.objects.create_user(username="second", email="")
        self.assertEqual(self.User.objects.filter(email="").count(), 2)

    def test_django_user_field_is_not_changed(self):
        """
        Our User declares its own email field instead of editing the one Django's AbstractUser shares
        """
        self.assertFalse(AbstractUser._meta.get_field("email").unique)

    @override_settings(CACHES=LOCAL_CACHE, RATE_LIMIT_ENABLED=True)
    @mock.patch("games.limits.time.time", return_value=1_000_000.0)  # one rate-limit window for the whole test
    def test_signup_attempts_are_rate_limited(self, _time):
        """
        Each signup attempt says whether a username is taken, so a visitor gets only a few a minute
        """
        for n in range(SIGNUPS_PER_MINUTE):
            self.assertEqual(self.signup("", email=f"p{n}@example.com").status_code, 200)
        response = self.signup("late_player", email="late@example.com")
        self.assertEqual(response.status_code, 429)
        self.assertFalse(self.User.objects.filter(username="late_player").exists())
        # Opening the page doesn't count
        self.assertEqual(self.client.get(reverse("signup")).status_code, 200)
