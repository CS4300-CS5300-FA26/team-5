"""Limits on what visitors can make the site do: IGDB and OpenAI calls per minute, Game rows and sessions."""

from http import HTTPStatus
from unittest.mock import patch

import redis
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Catalog, Game

# A cache of our own, so tests need no Redis and never touch the running app's counts
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
SMALL_LIMITS = {"search": 3, "describe": 2, "details": 3}

CELESTE = {
    "id": 1,
    "name": "Celeste",
    "summary": "Climb the mountain.",
    "rating": 4.5,
    "cover": "",
    "released": "2018-01-25",
    "genres": ["Platform"],
    "platforms": [{"id": 130, "name": "Nintendo Switch"}],
}


@override_settings(CACHES=LOCAL_CACHE, RATE_LIMIT_ENABLED=True)
@patch.dict("games.views.RATE_LIMITS", SMALL_LIMITS)
@patch("games.catalog.get_game_details", return_value=CELESTE)
@patch("games.views.search_by_description", return_value=([CELESTE], ["Platformer"]))
@patch("games.views.search_game", return_value=[CELESTE])
class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    def search(self, **params):
        return self.client.get(reverse("game_search"), {"q": "celeste", **params})

    def details(self, **meta):
        return self.client.get(reverse("game_details", args=[1]), **meta)

    def test_too_many_searches_get_429(self, *_):
        for _ in range(3):
            self.assertEqual(self.search().status_code, HTTPStatus.OK)

        response = self.search()

        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(response["Retry-After"], "60")
        self.assertContains(response, "Too many requests", status_code=HTTPStatus.TOO_MANY_REQUESTS)

    def test_a_limited_search_does_not_call_igdb(self, search_game, *_):
        for _ in range(4):
            self.search()

        self.assertEqual(search_game.call_count, 3)

    def test_search_by_description_has_its_own_lower_limit(self, search_game, search_by_description, _):
        for _ in range(2):
            self.assertEqual(self.search(mode="describe").status_code, HTTPStatus.OK)

        self.assertEqual(self.search(mode="describe").status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(search_by_description.call_count, 2)
        # Title search still works
        self.assertEqual(self.search().status_code, HTTPStatus.OK)

    def test_an_empty_search_does_not_count(self, *_):
        for _ in range(5):
            self.assertEqual(self.client.get(reverse("game_search")).status_code, HTTPStatus.OK)

        self.assertEqual(self.search().status_code, HTTPStatus.OK)

    def test_too_many_game_pages_get_429(self, search_game, search_by_description, get_game_details):
        for _ in range(3):
            self.assertEqual(self.details().status_code, HTTPStatus.OK)

        self.assertEqual(self.details().status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(get_game_details.call_count, 3)

    def test_each_visitor_has_their_own_limit(self, *_):
        for _ in range(3):
            self.details(REMOTE_ADDR="203.0.113.1")

        self.assertEqual(self.details().status_code, HTTPStatus.OK)

    @override_settings(ON_HEROKU=True)
    def test_on_heroku_the_routers_address_counts_not_a_faked_one(self, *_):
        # Heroku's router adds the visitor's real address to the end of X-Forwarded-For.
        # Anything before it came from the visitor, so changing it gives no new allowance.
        for fake in ("1.1.1.1", "2.2.2.2", "3.3.3.3"):
            self.assertEqual(self.details(HTTP_X_FORWARDED_FOR=f"{fake}, 198.51.100.7").status_code, HTTPStatus.OK)

        self.assertEqual(
            self.details(HTTP_X_FORWARDED_FOR="4.4.4.4, 198.51.100.7").status_code, HTTPStatus.TOO_MANY_REQUESTS
        )
        self.assertEqual(self.details(HTTP_X_FORWARDED_FOR="198.51.100.8").status_code, HTTPStatus.OK)

    def test_limits_reset_after_a_minute(self, *_):
        with patch("games.limits.time.time", return_value=120.0):
            for _ in range(4):
                self.details()
        with patch("games.limits.time.time", return_value=180.0):
            self.assertEqual(self.details().status_code, HTTPStatus.OK)

    def test_pages_still_work_when_redis_is_down(self, *_):
        error = redis.exceptions.ConnectionError("Redis is down")
        with patch.object(cache, "add", side_effect=error), patch.object(cache, "incr", side_effect=error):
            for _ in range(5):
                self.assertEqual(self.details().status_code, HTTPStatus.OK)

    @override_settings(RATE_LIMIT_ENABLED=False)
    def test_no_limit_when_turned_off(self, *_):
        for _ in range(5):
            self.assertEqual(self.details().status_code, HTTPStatus.OK)


@patch("games.catalog.get_game_details", return_value=CELESTE)
class ViewingGamesTests(TestCase):
    """Opening a game page shows IGDB's data but saves nothing. Only adding it to a library saves a Game."""

    def test_opening_a_game_does_not_save_it(self, _):
        response = self.client.get(reverse("game_details", args=[1]))

        self.assertContains(response, "Celeste")
        self.assertContains(response, "Climb the mountain.")
        self.assertFalse(Game.objects.exists())

    def test_logged_in_players_do_not_save_it_by_looking_either(self, _):
        user = get_user_model().objects.create_user(username="p1", password="Gr8Backlog!42")
        self.client.force_login(user)

        response = self.client.get(reverse("game_details", args=[1]))

        self.assertContains(response, "Add to library")
        self.assertFalse(Game.objects.exists())

    def test_adding_it_to_a_library_saves_it(self, _):
        user = get_user_model().objects.create_user(username="p1", password="Gr8Backlog!42")
        self.client.force_login(user)
        self.client.get(reverse("game_details", args=[1]))

        self.client.post(reverse("add_to_library", args=[1]))

        game = Game.objects.get(igdb_id=1)
        self.assertEqual(game.game_title, "Celeste")
        self.assertTrue(Catalog.objects.filter(user=user, games=game).exists())


@patch("games.views.search_game", return_value=[CELESTE])
class SearchSessionTests(TestCase):
    def test_a_visitors_search_creates_no_session(self, _):
        response = self.client.get(reverse("game_search"), {"q": "celeste"})

        self.assertContains(response, "Celeste")
        self.assertNotIn("sessionid", response.cookies)
        self.assertFalse(Session.objects.exists())

    def test_a_players_search_is_kept_for_an_igdb_outage(self, search_game):
        user = get_user_model().objects.create_user(username="p1", password="Gr8Backlog!42")
        self.client.force_login(user)
        self.client.get(reverse("game_search"), {"q": "celeste"})
        search_game.return_value = None

        response = self.client.get(reverse("game_search"), {"q": "celeste"})

        self.assertFalse(response.context["error"])
        self.assertContains(response, "Celeste")

    def test_long_searches_are_cut_to_the_search_box_length(self, search_game):
        self.client.get(reverse("game_search"), {"q": "a" * 1000})

        search_game.assert_called_once_with("a" * 300)
