from django.test import TestCase, override_settings, RequestFactory, SimpleTestCase
from django.conf import settings
from django.contrib.auth import get_user_model, authenticate
from django.urls import reverse
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from .models import Profile
from django import forms
from django.core.files.base import ContentFile
from .custom_validators import OUTPUT_SIDE, clean_avatar_upload

# Create your tests here.

User = get_user_model()
PASSWORD = "1FindY0urL@ckoFP@$$w0RDSD1$turbing"
NEW_PASSWORD = "Sw33t-Dee-Is-a-B1rd!"
CHANGE_USERNAME_TEMPLATE = "profiles/change_username.html"
DIFFERENT_USERNAME = "dennis_reynolds"
CHANGE_AVATAR_TEMPLATE = "profiles/change_avatar.html"

TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def make_image(filename="avatar.png", image_format="PNG"):
    """
    Function that makes an image in memory
    """
    buffer = BytesIO()
    Image.new("RGB", (10, 10), "red").save(buffer, image_format)
    return SimpleUploadedFile(filename, buffer.getvalue())


def raw_image(fmt="PNG", size=(32, 32), mode="RGB"):
    """
    Bytes of a real image in the given format
    """
    buf = BytesIO()
    Image.new(mode, size).save(buf, format=fmt)
    return buf.getvalue()


def raw_upload(data, name="a.png"):
    return SimpleUploadedFile(name, data)


class ChangeUsernameTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="dennis", email="dennis@paddyspub.com", password=PASSWORD)
        self.other = User.objects.create_user(username="charlie", email="charlie@paddyspub.com", password=PASSWORD)
        self.url = reverse("profiles:change_username")

    def login(self):
        """
        Function that logs in the "dennis" user
        """
        self.client.force_login(self.user)

    def post_username(self, username, password=PASSWORD, **extra_data):
        """
        Submit a username change with the current password
        """
        data = {"username": username, "current_password": password}
        data.update(extra_data)
        return self.client.post(self.url, data)

    def test_anonymous_get_redirected(self):
        """
        Test that anonymous users are redirected to login
        """
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn(settings.LOGIN_URL, response["Location"])

    def test_anonymous_post_changes_nothing(self):
        """
        Test that anonymous users cannot change a username
        """
        response = self.client.post(
            self.url,
            {
                "username": "Dr.Mantis-Toboggan",
                "current_password": PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 302)

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_current_user_is_prefilled(self):
        """
        Test that the current username is prefilled in the form.
        """
        self.login()
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, CHANGE_USERNAME_TEMPLATE)
        self.assertEqual(response.context["form"].initial["username"], "dennis")
        self.assertContains(response, "dennis")

    def test_successful_username_change(self):
        """
        Test that a valid username and correct password allows a user to change
        their username
        """
        self.login()

        response = self.post_username(DIFFERENT_USERNAME, follow=True)

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, DIFFERENT_USERNAME)
        self.assertEqual(response.status_code, 302)

    def test_user_stays_logged_in_after_change(self):
        """
        Test that the authenticated user stays logged in after they change their
        password
        """
        self.login()
        self.post_username(DIFFERENT_USERNAME)

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_old_username_is_allowed(self):
        """
        Test that the old username of the user can be allowed
        """
        self.login()
        response = self.post_username("dennis")

        self.assertEqual(response.status_code, 302)

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_duplicate_username_fails(self):
        """
        Test that when a user tries to change their name to another user,
        it fails
        """
        self.login()
        response = self.post_username("charlie")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "That username is taken")

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_duplicate_username_is_case_insensitive(self):
        """
        Test that when a user tries to change their name to another user,
        modifying capitalization, it still fails
        """
        self.login()
        response = self.post_username("Charlie")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "That username is taken")

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_empty_username_is_rejected(self):
        """
        Test that if a user leaves the field empty and tries to change their password,
        it fails
        """
        self.login()
        response = self.post_username("")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["username"])

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_invalid_character_is_rejected(self):
        """
        Test that usernames containing invalid characters such as spaces are rejected
        """
        self.login()
        response = self.post_username("Frank Reynolds")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["username"])

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_username_too_long_rejected(self):
        """
        Test that if a user enters a username exceeding the threshold, it gets rejected
        """
        self.login()
        response = self.post_username("D" * 151)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["username"])

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_incorrect_password_prevents_username_change(self):
        """
        Test that a user entering an incorrect password prevents a username change.
        """
        self.login()
        response = self.post_username(DIFFERENT_USERNAME, password="wrongpassword123")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Incorrect password")

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_empty_password_field_prevents_username_change(self):
        """
        Test that if a user leaves the password field empty, no change
        occurs
        """
        self.login()
        response = self.post_username(DIFFERENT_USERNAME, password="")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["current_password"])

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_correct_password_allows_username_change(self):
        """
        Test that a user entering the correct password allows the username change to happen
        """
        self.login()
        response = self.post_username(DIFFERENT_USERNAME, follow=True)

        self.assertRedirects(response, self.url)

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, DIFFERENT_USERNAME)

    def test_non_ascii_is_rejected(self):
        """
        Test that usernames containing non-ASCII characters are rejected
        """
        self.login()

        response = self.post_username("él")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["username"])

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")

    def test_reserved_username_is_rejected(self):
        """
        Names like "admin" would let a player pass as the site's staff
        """
        self.login()

        response = self.post_username("Admin")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["username"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "dennis")


class ChangePasswordTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="Mac", email="mac@paddyspub.com", password=PASSWORD)
        self.url = reverse("profiles:change_password")

    def login(self):
        """
        Function that logs in the 'Mac' user
        """
        user = User.objects.get(username="Mac")
        self.client.force_login(user)

    def post_password_change(self, old=PASSWORD, new=NEW_PASSWORD, confirm=None):
        """
        Change the password. If confirm is None then have the password match, else use confirm as second password
        """
        return self.client.post(
            self.url, {"old_password": old, "new_password1": new, "new_password2": new if confirm is None else confirm}
        )

    def test_anonymous_redirect_to_login(self):
        """
        Test that if an unauthenticated user manually tries to go to this URL they are redirected
        to the login page
        """
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(settings.LOGIN_URL, response["Location"])

    def test_anonymous_post_changes_nothing(self):
        response = self.post_password_change()
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_password_values_are_not_rendered_back(self):
        """
        Test that the password values are not rendered back to the user
        """
        self.login()
        response = self.post_password_change(confirm="something-else-entirely")
        self.assertNotContains(response, NEW_PASSWORD)
        self.assertNotContains(response, PASSWORD)

    def test_successful_password_change(self):
        """
        Test that a user can successfully change their password when both new passwords match
        and old password is correct
        """
        self.login()
        response = self.client.post(
            self.url,
            {"old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
            follow=True,
        )
        self.assertRedirects(response, self.url)
        self.assertContains(response, "Your password has been updated!")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))

    def test_user_stays_logged_in_after_change(self):
        """
        Test that the user stays logged in after a successful password change
        """
        self.login()
        self.post_password_change()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_old_password_stops_working_after_change(self):
        """
        Test that the old password no longer logs the user in once they successfully change their password
        """
        self.login()
        response = self.post_password_change()

        self.assertEqual(response.status_code, 302)

        self.user.refresh_from_db()

        self.assertFalse(self.user.check_password(PASSWORD))
        self.assertTrue(self.user.check_password(NEW_PASSWORD))

        self.client.logout()

        request = RequestFactory().post("/accounts/login/")

        self.assertIsNone(authenticate(request, username="Mac", password=PASSWORD))

        self.assertIsNotNone(authenticate(request, username="Mac", password=NEW_PASSWORD))

    def test_wrong_current_rejected(self):
        """
        Test that when the user enters the wrong current password, it is rejected
        """
        self.login()
        response = self.post_password_change(old="notthepassword")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["old_password"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_confirmation_mismatch_rejected(self):
        """
        Test that when the user enters 2 different passwords when changing it fails
        """
        self.login()
        response = self.post_password_change(confirm="Different-P@$$w0rd")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["new_password2"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_password_too_short(self):
        """
        Test that if the password is not enough characters long, it is rejected
        """
        self.login()
        response = self.post_password_change(new="aB!")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["new_password2"])

    def test_common_password(self):
        """
        Test that a common password is rejected
        """
        self.login()
        response = self.post_password_change(new="password")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["new_password2"])

    def test_numeric_only_password(self):
        """
        Test that only numeric passwords are rejected
        """
        self.login()
        response = self.post_password_change(new="289123908341092")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["new_password2"])

    def test_empty_fields(self):
        """
        Test that when leaving the fields empty it rejects
        """
        self.login()
        response = self.post_password_change(old="", new="")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)


class ChangeAvatarTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media_root, STORAGES=TEST_STORAGES)
        override.enable()

        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)

        self.user = User.objects.create_user(username="dee", email="dee@paddyspub.com", password=PASSWORD)
        self.other_user = User.objects.create_user(username="frank", email="frank@paddyspub.com", password=PASSWORD)
        self.url = reverse("profiles:change_avatar")

    def login(self, user):
        """
        Helper function to force login a user
        """
        user = User.objects.get(username=user)
        self.client.force_login(user)

    def upload(self, image=None, **kargs):
        """
        Post an image to the change avatar page, creates PNG if none is supplied
        """
        return self.client.post(self.url, {"avatar": image or make_image()}, **kargs)

    def test_profile_is_created_automatically(self):
        """
        Test that when creating a new user, their profile is automatically generated
        """
        self.assertTrue(Profile.objects.filter(user=self.user).exists())

    def test_anonymous_get_redirected(self):
        """
        Test that if an unauthenticated user tries to access the change avatar page, they are redirected to login
        """
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(settings.LOGIN_URL, response["Location"])

    def test_anonymous_post_changes_nothing(self):
        """
        Test that if an unauthenticated user sends a POST request to upload an avatar, nothing is saved
        """
        response = self.upload()
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_page_loads_for_authenticated_user(self):
        """
        Test that an authenticated user can load the change avatar page using the correct template
        """
        self.login("dee")
        response = self.upload(follow=True)
        self.assertRedirects(response, self.url)
        self.assertContains(response, "Avatar updated.")

        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.avatar.name, f"avatars/user_{self.user.id}.png")
        self.assertTrue(Path(profile.avatar.path).exists())

    def test_non_image_rejected(self):
        """
        Test that if a file which is not a valid image is rejected
        """
        self.login("dee")

        fake = SimpleUploadedFile("not_an_image.png", b"this is not an image")
        response = self.upload(fake)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["avatar"])
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_image_over_limit_is_rejected(self):
        """
        Test that an image larger than the size limit is rejected
        """
        self.login("dee")

        # lower the size limit rather than creating a big image
        with patch("profiles.custom_validators.MAX_AVATAR_BYTES", 10):
            response = self.upload()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Image must be smaller than")
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_empty_upload_changes_nothing(self):
        """
        Test that submitting the form with no file does not alter the profile
        """
        self.login("dee")
        self.upload()

        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Profile.objects.get(user=self.user).avatar)

    def test_replacing_avatar_leaves_single_file(self):
        """
        Test that replacing an avatar keeps the same filename and leaves 0 duplicates
        """
        self.login("dee")

        self.upload(make_image("first.png", "PNG"))
        self.upload(make_image("second.png", "JPEG"))

        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.avatar.name, f"avatars/user_{self.user.id}.png")
        self.assertEqual(len(list(Path(self.media_root, "avatars").iterdir())), 1)

    def test_replacing_legacy_jpg_avatar_deletes_old_file(self):
        """
        Test that an avatar stored before the re-encode fix is removed on next upload
        """
        self.login("dee")
        profile = Profile.objects.get(user=self.user)
        profile.avatar.save("legacy.jpg", ContentFile(raw_image("JPEG")), save=True)
        old_path = Path(profile.avatar.path)
        self.assertTrue(old_path.exists())

        self.upload()

        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.avatar.name, f"avatars/user_{self.user.id}.png")
        self.assertFalse(old_path.exists())
        self.assertTrue(Path(profile.avatar.path).exists())

    def test_remove_avatar(self):
        """
        Test that removing an avatar clears the field and deletes the file from FS
        """
        self.login("dee")
        self.upload()
        path = Path(Profile.objects.get(user=self.user).avatar.path)

        response = self.client.post(self.url, {"remove": "1"}, follow=True)
        self.assertRedirects(response, self.url)
        self.assertContains(response, "Avatar removed.")
        self.assertFalse(Profile.objects.get(user=self.user).avatar)
        self.assertFalse(path.exists())

    def test_remove_with_no_avatar_does_not_crash(self):
        """
        Test that removing an avatar when the user does not have one does not crash the application
        """
        self.login("dee")
        response = self.client.post(self.url, {"remove": "1"})
        self.assertEqual(response.status_code, 302)

    def test_avatar_stays_after_username_change(self):
        """
        Test that the avatar is still associated with the profile even if a user changes their username
        """
        self.login("dee")
        self.upload()

        self.client.post(reverse("profiles:change_username"), {"username": DIFFERENT_USERNAME})

        self.user.refresh_from_db()
        self.assertTrue(self.user.profile.avatar)

    def test_navbar_shows_custom_avatar(self):
        """
        Test that the navbar shows the uploaded image rather than the placeholder
        """
        self.login("dee")
        self.upload()

        response = self.client.get(self.url)
        profile = Profile.objects.get(user=self.user)
        self.assertContains(response, 'class="avatar avatar-sm"')
        self.assertContains(response, profile.avatar.url)
        self.assertNotContains(response, "avatar-sm avatar-placeholder")

    def test_settings_dropdown_has_change_avatar_link(self):
        """
        Test that the settings dropdown in the navbar links to the change avatar page
        """
        self.login("dee")
        response = self.client.get(self.url)
        self.assertContains(response, "Change Avatar")
        self.assertContains(response, f'href="{self.url}"')

    def test_user_cannot_change_other_user_avatar(self):
        """
        Test that uploading an avatar only changes the logged in user's profile and not another users
        """
        self.login("dee")
        self.client.post(self.url, {"avatar": make_image(), "user": self.other_user.pk})
        self.assertTrue(Profile.objects.get(user=self.user).avatar)
        self.assertFalse(Profile.objects.get(user=self.other_user).avatar)

    def test_deleting_user_deletes_avatar_file(self):
        """
        Test that deleting a user also deletes their avatar file from the disk
        """
        self.login("dee")
        self.upload()
        path = Path(Profile.objects.get(user=self.user).avatar.path)
        self.assertTrue(path.exists())

        self.user.delete()
        self.assertFalse(path.exists())

    def test_deleting_profile_deletes_avatar_file(self):
        """
        Test that when deleiting a profile directly it also removes the avatar file from the disk
        """
        self.login("dee")
        self.upload()
        profile = Profile.objects.get(user=self.user)
        path = Path(profile.avatar.path)

        profile.delete()
        self.assertFalse(path.exists())

    def test_polyglot_script_not_stored(self):
        """
        Test that a GIF with a script appended is stored without the script
        """
        self.login("dee")
        polyglot = raw_image("GIF") + b"<script>alert(1)</script>"

        response = self.upload(raw_upload(polyglot, "p.gif"))
        self.assertEqual(response.status_code, 302)

        path = Path(Profile.objects.get(user=self.user).avatar.path)
        self.assertNotIn(b"<script", path.read_bytes())
        self.assertEqual(Image.open(path).format, "PNG")

    def test_stored_avatar_is_nonempty_valid_png(self):
        """
        Test that the stored file is a real, fully decodable PNG and not an empty file
        """
        self.login("dee")
        self.upload(raw_upload(raw_image("JPEG"), "photo.jpg"))

        profile = Profile.objects.get(user=self.user)
        path = Path(profile.avatar.path)
        self.assertEqual(profile.avatar.name, f"avatars/user_{self.user.id}.png")
        self.assertGreater(path.stat().st_size, 0)
        img = Image.open(path)
        img.load()  # Forces a full decode
        self.assertEqual(img.format, "PNG")

    def test_eps_rejected(self):
        """
        Test that non-web formats (EPS for example), are rejected
        """
        self.login("dee")
        response = self.upload(raw_upload(raw_image("EPS"), "a.eps"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["avatar"])
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_svg_rejected(self):
        """
        Test that an image wider than MAX_SIDE is rejected even though tht efile is small
        """
        self.login("dee")
        response = self.upload(raw_upload(raw_image("PNG", size=(2049, 10))))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "pixels on each side".replace("pixels", "px"))
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_large_image_is_shrunk(self):
        """
        Test that stored avatars are shrunken down to fit OUTPUT_SIDE
        """
        self.login("dee")
        self.upload(raw_upload(raw_image("PNG", size=(2000, 1000))))

        path = Path(Profile.objects.get(user=self.user).avatar.path)
        self.assertEqual(max(Image.open(path).size), OUTPUT_SIDE)


class AvatarValidatorTests(SimpleTestCase):
    def read(self, result):
        result.seek(0)
        return result.read()

    def test_result_is_nonempty_valid_png(self):
        """
        Result must contain real PNG data and not an empty buffer
        """
        result = clean_avatar_upload(raw_upload(raw_image("PNG")))

        self.assertEqual(result.name, "avatar.png")
        self.assertGreater(result.size, 0)
        img = Image.open(BytesIO(self.read(result)))

        img.load()
        self.assertEqual(img.format, "PNG")

    def test_jpeg_and_gif_are_converted_to_png(self):
        """
        Test that both JPEG and GIF files are standardized to PNG files
        """
        for format in ("JPEG", "GIF"):
            with self.subTest(fmt=format):
                result = clean_avatar_upload(raw_upload(raw_image(format), f"a.{format.lower()}"))
                self.assertEqual(Image.open(BytesIO(self.read(result))).format, "PNG")

    def test_trailing_script_is_stripped(self):
        """
        Test that polyglots get stripped
        """
        polyglot = raw_image("GIF") + b"<script>alert(1)</script>"
        result = clean_avatar_upload(raw_upload(polyglot, "p.gif"))
        self.assertNotIn(b"<script", self.read(result))

    def test_trailing_bytes_on_png_are_stripped(self):
        """
        Test that appended bytes are stripped. Obviously a php script will fail
        since we dont run php but still good to check
        """
        polyglot = raw_image("PNG") + b"<?php system($_GET['c']); ?>"
        result = clean_avatar_upload(raw_upload(polyglot))
        self.assertNotIn(b"<?php", self.read(result))

    def test_disallowed_formats_rejected(self):
        for format, name in (
            ("EPS", "a.eps"),
            ("BMP", "a.bmp"),
            ("TIFF", "a.tiff"),
        ):
            with self.subTest(fmt=format):
                with self.assertRaises(forms.ValidationError):
                    clean_avatar_upload(raw_upload(raw_image(format), name))

    def test_svg_rejected(self):
        svg_file = b'<svg xmlns="https://www.w3.org/2000/svg" onload="alert(1)"></svg>'
        with self.assertRaises(forms.ValidationError):
            clean_avatar_upload(raw_upload(svg_file, "a.svg"))

    def test_non_image_bytes_rejected(self):
        with self.assertRaises(forms.ValidationError):
            clean_avatar_upload(raw_upload(b"not an image"))

    def test_truncated_image_rejected(self):
        with self.assertRaises(forms.ValidationError):
            clean_avatar_upload(raw_upload(raw_image("PNG", size=(200, 200))[:60]))

    def test_oversized_dimensions_rejected(self):
        with self.assertRaises(forms.ValidationError):
            clean_avatar_upload(raw_upload(raw_image("PNG", size=(2049, 10))))

    def test_max_side_exactly_is_accepted(self):
        result = clean_avatar_upload(raw_upload(raw_image("PNG", size=(2048, 10))))
        self.assertGreater(result.size, 0)

    def test_oversized_file_rejected(self):
        with patch("profiles.custom_validators.MAX_AVATAR_BYTES", 10):
            with self.assertRaises(forms.ValidationError):
                clean_avatar_upload(raw_upload(raw_image("PNG")))

    def test_large_image_is_shrunk(self):
        large = clean_avatar_upload(raw_upload(raw_image("PNG", size=(2000, 1000))))

        self.assertEqual(
            Image.open(BytesIO(self.read(large))).size,
            (
                OUTPUT_SIDE,
                OUTPUT_SIDE // 2,
            ),
        )
