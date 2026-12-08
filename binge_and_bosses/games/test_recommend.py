import json
from datetime import date
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from openai import APIConnectionError

from .models import Catalog, Game

URL = "/recommendations/"
ERROR = "Could not load recommendations. Try again."


@override_settings(
    OPENAI_API_KEY="test-key",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class RecommendationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.player = get_user_model().objects.create_user(username="player", email="player@example.com")
        cls.other = get_user_model().objects.create_user(username="other", email="other@example.com")
        for i, rating in enumerate([3, 5, 4], start=1):
            game = Game.objects.create(
                igdb_id=i, game_title=f"Rated {i}", game_release=date(2020, 1, 1), game_rating=4
            )
            Catalog.objects.create(user=cls.player, games=game, rating=rating, status=Catalog.Status.COMPLETED)
        cls.backlog = Game.objects.create(igdb_id=4, game_title="Backlog game", game_rating=4)
        Catalog.objects.create(user=cls.player, games=cls.backlog)
        # Games saved before the IGDB switch can still carry their old RAWG IDs.
        cls.saved = Game.objects.create(igdb_id=9, game_title="Already playing", game_rating=4)
        Catalog.objects.create(user=cls.player, games=cls.saved, status=Catalog.Status.PLAYING)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.player)
        self.create = self.enterContext(patch("games.describe.OpenAI")).return_value.responses.create
        self.igdb = self.enterContext(patch("games.igdb_client._query"))
        self.answer = self.create.return_value
        self.answer.output_text = '{"games": [{"title": "New game", "year": 2024, "reason": "A new challenge."}]}'
        self.igdb.return_value = [{"id": 42, "name": "New game", "first_release_date": 1704067200}]

    def test_requires_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(URL), f"/accounts/login/?next={URL}", fetch_redirect_response=False)

    def test_an_unrated_game_does_not_count(self):
        Catalog.objects.create(user=self.other, games=self.backlog, rating=5)
        Catalog.objects.filter(user=self.player, rating=3).update(rating=None)
        response = self.client.get(URL)
        self.assertContains(response, "Rate 1 more game")
        self.create.assert_not_called()
        self.igdb.assert_not_called()

    def suggest(self, titles):
        self.answer.output_text = json.dumps(
            {"games": [{"title": title, "year": 2024, "reason": f"Reason for {title}."} for title in titles]}
        )

    def igdb_rows(self, first, last):
        return [
            {
                "id": i + 100,
                "name": f"Pick {i}",
                "first_release_date": 1704067200,
                "cover": {"image_id": "cover"},
                "summary": "An open world.",
                "game_type": 0,
                "total_rating": 80,
                "genres": [{"name": "Adventure"}],
                "platforms": [{"id": 6, "name": "PC"}],
            }
            for i in range(first, last + 1)
        ]

    def page(self, count=None):
        response = self.client.get(URL, {} if count is None else {"count": count})
        self.assertEqual(response.status_code, 200)
        return BeautifulSoup(response.content, "html.parser")

    def test_shows_ten_verified_unowned_picks_in_model_order_with_matching_reasons(self):
        self.suggest(["Made Up", "Already playing", *[f"Pick {i}" for i in range(29, 0, -1)]])
        self.igdb.return_value = [{"id": 5, "name": "Already playing"}, *self.igdb_rows(1, 29)]

        page = self.page()
        cards = page.select("main article")
        self.assertEqual([card.h2.get_text(strip=True) for card in cards], [f"Pick {i}" for i in range(29, 19, -1)])
        for i, card in zip(range(29, 19, -1), cards):
            self.assertIn(f"Reason for Pick {i}.", card.get_text())
            self.assertIn("2024", card.get_text())
            self.assertIn("cover.jpg", card.img["src"])
            self.assertIn("An open world.", card.get_text())
            self.assertIn("Main game", card.get_text())
            self.assertIn("Adventure", card.get_text())
            platform = card.select_one("a.search-platform")
            self.assertIsNotNone(platform)
            self.assertEqual(platform.get_text(strip=True), "PC")
            self.assertEqual(platform["href"], reverse("platform_details", args=[6]))
            self.assertIn("4.0", card.get_text())
            self.assertFalse(card.select_one(".status-in-library"))
            self.assertEqual(card.h2.a["href"], f"/{i + 100}/")
        self.assertEqual(page.select_one('main a[data-ai-loading="recommendations"]')["href"], "?count=20#pick-11")
        self.assertNotIn('"Pick 1"', self.igdb.call_args.args[0])
        self.igdb.assert_called_once()
        self.assertEqual(
            json.loads(self.create.call_args.kwargs["input"]),
            {"rated": [["Rated 2", 2020, 5], ["Rated 3", 2020, 4], ["Rated 1", 2020, 3]], "backlog": ["Backlog game"]},
        )

    def test_count_defaults_and_rounds_down_to_a_page_step(self):
        self.suggest([f"Pick {i}" for i in range(1, 31)])
        self.igdb.return_value = self.igdb_rows(1, 30)
        for count, expected in [("bad", 10), ("²", 10), (-30, 10), (19, 10), (29, 20), (30, 30)]:
            with self.subTest(count=count):
                self.assertEqual(len(self.page(count).select("main article")), expected)
        self.create.assert_called_once()

    def test_load_more_appends_in_order_and_excludes_all_old_suggestions(self):
        self.suggest(["Made Up", *[f"Pick {i}" for i in range(1, 13)]])
        self.igdb.return_value = self.igdb_rows(1, 12)
        self.assertEqual(len(self.page().select("main article")), 10)
        cached = self.page(10)
        self.assertEqual(cached.select_one("#pick-10 h2").get_text(strip=True), "Pick 10")
        self.create.assert_called_once()

        self.suggest(["Pick 1", *[f"Pick {i}" for i in range(13, 19)]])
        self.igdb.return_value = self.igdb_rows(1, 18)
        page = self.page(20)
        exclusions = json.loads(self.create.call_args.kwargs["input"])["excluded"]
        self.assertEqual(exclusions, ["Made Up", *[f"Pick {i}" for i in range(1, 13)]])
        self.assertEqual(
            [card.h2.get_text(strip=True) for card in page.select("main article")], [f"Pick {i}" for i in range(1, 19)]
        )
        self.assertEqual(page.select_one("#pick-11 h2").get_text(strip=True), "Pick 11")
        self.assertEqual(page.select_one('main a[data-ai-loading="recommendations"]')["href"], "?count=30#pick-19")
        self.assertEqual(len(self.page(20).select("main article")), 18)
        self.assertEqual(self.create.call_count, 2)
        self.assertEqual(self.igdb.call_count, 2)

    def test_load_more_disappears_when_no_new_games_are_verified(self):
        self.assertTrue(self.page().select_one("main a[data-ai-loading]"))
        self.suggest(["New game", "Made Up"])
        page = self.page(20)
        self.assertEqual(len(page.select("main article")), 1)
        self.assertIsNone(page.select_one("main a[data-ai-loading]"))
        self.page(30)
        self.assertEqual(self.create.call_count, 2)

    def test_load_more_stays_when_every_cached_pick_is_now_owned(self):
        self.assertEqual(len(self.page().select("main article")), 1)
        game = Game.objects.create(igdb_id=42, game_title="New game", game_rating=4)
        Catalog.objects.create(user=self.player, games=game, status=Catalog.Status.PLAYING)  # backlog unchanged

        page = self.page()
        self.assertEqual(page.select("main article"), [])
        self.assertEqual(page.select_one('main a[data-ai-loading="recommendations"]')["href"], "?count=20#pick-1")

        self.suggest(["Next game"])
        self.igdb.return_value = [{"id": 43, "name": "Next game", "first_release_date": 1704067200}]
        titles = [card.h2.get_text(strip=True) for card in self.page(20).select("main article")]
        self.assertEqual(titles, ["Next game"])

    def test_a_count_above_fifty_shows_at_most_fifty_and_hides_load_more(self):
        for first, last in [(1, 30), (31, 60)]:
            self.suggest([f"Pick {i}" for i in range(first, last + 1)])
            self.igdb.return_value = self.igdb_rows(first, last)
            if first == 1:
                self.page()
        page = self.page(100)
        self.assertEqual(len(page.select("main article")), 50)
        self.assertEqual(page.select_one("#pick-50 h2").get_text(strip=True), "Pick 50")
        self.assertIsNone(page.select_one("main a[data-ai-loading]"))
        self.assertTrue(self.page().select_one("main a[data-ai-loading]"))
        self.assertEqual(self.create.call_count, 2)

    def test_overlapping_requests_display_the_same_cached_continuation(self):
        self.suggest([f"Pick {i}" for i in range(1, 11)])
        self.igdb.return_value = self.igdb_rows(1, 20)
        self.page()
        self.suggest(["Pick 12"])
        later_response = Mock(output_text=self.answer.output_text)

        def overlap(**_):
            self.create.side_effect = None
            self.suggest(["Pick 11"])
            self.assertEqual(self.page(20).select_one("#pick-11 h2").get_text(strip=True), "Pick 11")
            return later_response

        self.create.side_effect = overlap
        self.assertEqual(self.page(20).select_one("#pick-11 h2").get_text(strip=True), "Pick 11")
        self.assertEqual(self.page(20).select_one("#pick-11 h2").get_text(strip=True), "Pick 11")

    def test_cache_reuses_picks_until_a_rating_changes_and_keeps_players_separate(self):
        self.assertContains(self.client.get(URL), "A new challenge.")
        self.answer.output_text = self.answer.output_text.replace("A new challenge.", "A fresh reason.")
        self.assertContains(self.client.get(URL), "A new challenge.")

        for entry in Catalog.objects.filter(user=self.player):
            Catalog.objects.create(user=self.other, games=entry.games, rating=entry.rating, status=entry.status)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(URL), "A fresh reason.")
        self.client.force_login(self.player)
        self.assertContains(self.client.get(URL), "A new challenge.")

        Catalog.objects.filter(user=self.player, rating=3).update(rating=5)
        self.assertContains(self.client.get(URL), "A fresh reason.")
        self.assertEqual(self.create.call_count, 3)

    def test_a_game_added_after_the_cache_was_filled_is_hidden(self):
        self.assertContains(self.client.get(URL), "New game")
        game = Game.objects.create(igdb_id=42, game_title="Older name", game_rating=4)
        Catalog.objects.create(user=self.player, games=game, status=Catalog.Status.PLAYING)
        self.assertNotContains(self.client.get(URL), "New game")
        self.create.assert_called_once()

    def test_missing_key_shows_an_error(self):
        self.assertContains(self.client.get(URL), "New game")
        with self.settings(OPENAI_API_KEY=""):
            self.assertContains(self.client.get(URL), ERROR)
        self.create.assert_called_once()

    def test_provider_failures_show_an_error_and_can_be_retried(self):
        self.create.side_effect = APIConnectionError(request=Mock())
        self.assertContains(self.client.get(URL), ERROR)
        self.create.side_effect = None
        self.igdb.return_value, rows = None, self.igdb.return_value
        self.assertContains(self.client.get(URL), ERROR)
        self.igdb.return_value = rows
        self.assertContains(self.client.get(URL), "New game")

    @override_settings(RATE_LIMIT_ENABLED=True)
    def test_the_eleventh_request_in_a_minute_is_limited(self):
        with patch("games.limits.time.time", return_value=1000):
            for _ in range(10):
                self.assertEqual(self.client.get(URL).status_code, 200)
            response = self.client.get(URL)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "60")
