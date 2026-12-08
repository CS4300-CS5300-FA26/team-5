import json
import os
import re
import subprocess
import sys
from unittest.mock import patch

from bs4 import BeautifulSoup
from django.conf import settings
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse

from games.models import Game

User = get_user_model()


class NavBarUnauthenticated(TestCase):
    """
    What unauthenticated user's will see for the navbar
    """

    def nav(self, url="/"):
        return BeautifulSoup(self.client.get(url).content, "html.parser").select_one("nav")

    def test_navbar_brand_exists_and_links(self):
        """
        Test that on the navbar at the index, there exists
        the 'Binge and Bosses' link that redirects to '/'
        """
        response = self.client.get("/")
        self.assertContains(response, 'class="navbar-brand"')
        self.assertContains(response, 'href="/"')
        self.assertContains(response, "Binge and Bosses")

    def test_login_link_exists(self):
        """
        Test that on the navbar at the index, there exists
        the 'Log in' link that will redirect to '/accounts/login'
        """
        self.assertIsNotNone(self.nav().find("a", href=reverse("login"), string=re.compile("Log in")))

    def test_signup_link_exists(self):
        """
        Test that the signup link in the navbar exists
        """
        self.assertIsNotNone(self.nav().find("a", href=reverse("signup"), string=re.compile("Sign up")))

    def test_logout_and_greeting_are_hidden(self):
        """
        Test that, when you are not logged in, you do not see indicators
        of authentication
        """
        response = self.client.get("/")
        self.assertNotContains(response, reverse("logout"))
        self.assertIsNone(self.nav().select_one("[data-account-menu]"))

    def test_settings_dropdown_is_hidden(self):
        """
        Test that when not logged in you cannot see 'settings' tab
        """
        response = self.client.get("/")
        self.assertNotContains(response, "Settings")
        self.assertNotContains(response, reverse("profiles:change_username"))
        self.assertNotContains(response, reverse("profiles:change_password"))

    def test_same_links_as_a_player(self):
        """
        Test that visitors see the same Library and Friends links as players; they lead to the login page
        """
        links = [a["href"] for a in self.nav().select(".topbar-links a")]
        self.assertEqual(links, [reverse("library"), reverse("friends:index")])


class NavBarSearchTests(TestCase):
    """
    The search box sits in the navbar on every page, with the AI mode switch
    """

    def nav(self, url, params=None):
        return BeautifulSoup(self.client.get(url, params).content, "html.parser").select_one("nav")

    def test_every_page_has_the_search_box(self):
        for url in ("/", reverse("login"), reverse("signup"), reverse("game_search")):
            with self.subTest(url=url):
                form = self.nav(url).select_one('form[role="search"]')
                box = form.select_one('input[name="q"]')

                self.assertEqual(form["action"], reverse("game_search"))
                self.assertEqual(form["method"], "get")
                self.assertIsNotNone(form.find("label", attrs={"for": box["id"]}))
                self.assertIsNotNone(form.select_one('input[type="checkbox"][name="mode"][value="describe"]'))

    def test_search_page_keeps_the_query_and_the_mode(self):
        with patch("games.views.search_by_description", return_value=([], [])):
            form = self.nav(reverse("game_search"), {"q": "zelda but darker", "mode": "describe"}).select_one("form")

        self.assertEqual(form.select_one('input[name="q"]')["value"], "zelda but darker")
        self.assertTrue(form.select_one('input[name="mode"]').has_attr("checked"))

    def test_a_game_opened_from_ai_picks_keeps_the_query_and_the_mode(self):
        Game.objects.create(igdb_id=1, game_title="Celeste", game_description="", game_rating=4.0)

        nav = self.nav(reverse("game_details", args=[1]), {"q": "a hard platformer", "mode": "describe"})
        form = nav.select_one("form")

        self.assertEqual(form.select_one('input[name="q"]')["value"], "a hard platformer")
        self.assertTrue(form.select_one('input[name="mode"]').has_attr("checked"))

    def test_other_pages_start_empty_in_title_mode(self):
        form = self.nav("/", {"q": "zelda"}).select_one("form")

        self.assertFalse(form.select_one('input[name="q"]').get("value"))
        self.assertFalse(form.select_one('input[name="mode"]').has_attr("checked"))

    def test_every_page_has_the_search_script_and_loading_panel(self):
        html = BeautifulSoup(self.client.get(reverse("login")).content, "html.parser")
        loading = html.select_one("main [data-search-loading]")

        self.assertTrue(loading.has_attr("hidden"))
        self.assertEqual(loading["role"], "status")
        self.assertTrue(loading.select("[data-search-loading-step]"))
        self.assertTrue(any(script.get("src", "").endswith("js/search.js") for script in html.select("script")))


class NavBarAuthenticated(TestCase):
    """
    Basic Tests for when a user is authenticated
    """

    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="testpass123")
        self.client.force_login(self.user)

    def nav(self):
        return BeautifulSoup(self.client.get("/").content, "html.parser").select_one("nav")

    def test_account_menu_names_the_player(self):
        """
        Test that the account menu in the navbar names who is logged in
        """
        menu = self.nav().select_one("[data-account-menu]")
        self.assertIn("tester", menu.get_text())

    def test_logout_form_is_shown(self):
        """
        Test that the logout functionality is there
        """
        response = self.client.get("/")
        self.assertContains(response, f'action="{reverse("logout")}"')
        self.assertContains(response, "Log out")
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_login_link_is_hidden(self):
        """
        Test that the login and sign up buttons no longer exist once authenticated
        """
        nav = self.nav()
        self.assertIsNone(nav.find("a", href=reverse("login")))
        self.assertIsNone(nav.find("a", href=reverse("signup")))

    def test_library_link_is_shown(self):
        """
        Test that both the word Library and the link to Library are present
        """
        response = self.client.get("/")
        self.assertContains(response, reverse("library"))
        self.assertContains(response, "Library")

    def test_settings_link_visible(self):
        """
        Test that when you are logged in, the settings tab exists
        """
        response = self.client.get("/")
        self.assertContains(response, "Settings")
        self.assertContains(response, reverse("profiles:change_username"))
        self.assertContains(response, "Change Username")
        self.assertContains(response, "Change Password")

    def test_current_page_is_marked(self):
        """
        Test that the navbar marks the page you are on
        """
        page = BeautifulSoup(self.client.get(reverse("library")).content, "html.parser")
        current = page.select_one('nav .topbar-links a[aria-current="page"]')
        self.assertEqual(current["href"], reverse("library"))


class HttpsSettingsTests(TestCase):
    """Heroku sets DYNO on every dyno; there the site is HTTPS only. Locally it stays plain HTTP."""

    def run_with_settings(self, code, **env):
        # Run in a fresh process, since settings are read once at startup.
        clean_env = {key: value for key, value in os.environ.items() if key != "DYNO"}
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=settings.BASE_DIR,
            env={**clean_env, "DJANGO_SETTINGS_MODULE": "binge_and_bosses.settings", **env},
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)

    def load_settings(self, **env):
        return self.run_with_settings(
            "import json; from django.conf import settings as s; print(json.dumps([s.SECURE_PROXY_SSL_HEADER,"
            " s.SECURE_SSL_REDIRECT, s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE]))",
            **env,
        )

    def hsts_header(self, **env):
        # An HTTPS request (as Heroku's router forwards it) passed through Django's SecurityMiddleware.
        # secure=True makes it HTTPS locally too, so HSTS turned on outside Heroku would show up.
        return self.run_with_settings(
            "import json, django; django.setup();"
            " from django.http import HttpResponse; from django.middleware.security import SecurityMiddleware;"
            " from django.test import RequestFactory;"
            " request = RequestFactory().get('/', secure=True, HTTP_X_FORWARDED_PROTO='https');"
            " response = SecurityMiddleware(lambda request: HttpResponse())(request);"
            " print(json.dumps(response.headers.get('Strict-Transport-Security')))",
            **env,
        )

    def test_heroku_redirects_to_https_and_uses_secure_cookies(self):
        proxy_header, redirect, session_secure, csrf_secure = self.load_settings(DYNO="web.1")
        self.assertEqual(proxy_header, ["HTTP_X_FORWARDED_PROTO", "https"])
        self.assertTrue(redirect)
        self.assertTrue(session_secure)
        self.assertTrue(csrf_secure)

    def test_local_runs_stay_on_http(self):
        proxy_header, redirect, session_secure, csrf_secure = self.load_settings()
        self.assertIsNone(proxy_header)
        self.assertFalse(redirect)
        self.assertFalse(session_secure)
        self.assertFalse(csrf_secure)

    def test_heroku_sends_hsts_for_a_year_including_subdomains(self):
        self.assertEqual(self.hsts_header(DYNO="web.1"), "max-age=31536000; includeSubDomains")

    def test_local_runs_send_no_hsts(self):
        self.assertIsNone(self.hsts_header())


class ContentSecurityPolicyTests(TestCase):
    """Every page sends a CSP that only allows scripts from our static files and the Bootstrap CDN."""

    def load_csp_modes(self, **env):
        # Settings are read once at startup, so each check runs in a fresh process.
        code = (
            "import json; from django.conf import settings as s;"
            " print(json.dumps([bool(s.SECURE_CSP), bool(s.SECURE_CSP_REPORT_ONLY)]))"
        )
        clean_env = {key: value for key, value in os.environ.items() if key != "CSP_REPORT_ONLY"}
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=settings.BASE_DIR,
            env={**clean_env, "DJANGO_SETTINGS_MODULE": "binge_and_bosses.settings", **env},
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)

    @override_settings(SECURE_CSP=settings.CONTENT_SECURITY_POLICY, SECURE_CSP_REPORT_ONLY={})
    def test_pages_send_the_policy(self):
        response = self.client.get("/")
        policy = response.headers["Content-Security-Policy"]
        script_src = re.search(r"script-src ([^;]*)", policy).group(1)
        self.assertEqual(script_src.split(), ["'self'", "https://cdn.jsdelivr.net"])
        self.assertIn("object-src 'none'", policy)
        self.assertIn("frame-ancestors 'none'", policy)

    def test_policy_is_enforced_when_report_only_is_off(self):
        self.assertEqual(self.load_csp_modes(CSP_REPORT_ONLY="False"), [True, False])

    def test_report_only_mode_blocks_nothing(self):
        self.assertEqual(self.load_csp_modes(CSP_REPORT_ONLY="True"), [False, True])

    def test_templates_have_no_inline_event_handlers(self):
        # An enforced CSP blocks onclick="" and similar, so behaviour belongs in static JS files.
        handler = re.compile(r"<[^>]*\son[a-z]+\s*=", re.IGNORECASE)
        offenders = [
            str(path.relative_to(settings.BASE_DIR))
            for path in settings.BASE_DIR.rglob("templates/**/*.html")
            if handler.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(offenders, [])


class CloudinarySettingsTests(TestCase):
    """Turning on Cloudinary for uploads must not break the Heroku build or static files."""

    def run_with_cloudinary(self, *args):
        # Settings are read once at startup, so each check runs in a fresh process.
        return subprocess.run(
            [sys.executable, *args],
            cwd=settings.BASE_DIR,
            env={
                **os.environ,
                "DJANGO_SETTINGS_MODULE": "binge_and_bosses.settings",
                "DEBUG": "False",
                "REDIS_URL": "redis://127.0.0.1:1/0",
                "CLOUDINARY_CLOUD_NAME": "test-cloud",
                "CLOUDINARY_API_KEY": "test-key",
                "CLOUDINARY_API_SECRET": "test-secret",
            },
            capture_output=True,
            text=True,
            check=False,
        )

    def test_collectstatic_runs_with_cloudinary_vars(self):
        result = self.run_with_cloudinary("manage.py", "collectstatic", "--noinput", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr[-500:])

    def test_static_tags_work_with_cloudinary_vars_and_no_manifest(self):
        # Heroku may build the slug before the Cloudinary vars exist, so no manifest is written.
        code = (
            "import django; django.setup(); from django.templatetags.static import static;"
            " print(static('css/navbar.css'))"
        )
        result = self.run_with_cloudinary("-c", code)
        self.assertEqual(result.returncode, 0, result.stderr[-500:])
        self.assertEqual(result.stdout.strip(), "/static/css/navbar.css")


class PrivatePageCacheTests(TestCase):
    """
    A signed-in player's pages aren't stored by the browser, so on a shared computer the back
    button can't show them to the next person after logout
    """

    def test_signed_in_pages_are_not_stored(self):
        self.client.force_login(User.objects.create_user(username="alice", email="alice@example.com"))
        for name in ("library", "friends:index", "profiles:change_username"):
            with self.subTest(page=name):
                cache_control = self.client.get(reverse(name))["Cache-Control"]
                self.assertIn("no-store", cache_control)
                self.assertIn("private", cache_control)

    def test_visitor_pages_keep_normal_caching(self):
        self.assertNotIn("Cache-Control", self.client.get(reverse("index")))
