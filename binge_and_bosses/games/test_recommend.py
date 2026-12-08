import json
from datetime import date
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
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

    def test_shows_five_verified_unowned_picks_in_model_order_with_matching_reasons(self):
        titles = ["Made Up", "Already playing", "Pick 6", "Pick 5", "Pick 4", "Pick 3", "Pick 2", "Pick 1", "Ignored"]
        self.answer.output_text = json.dumps(
            {"games": [{"title": title, "year": 2024, "reason": f"Reason for {title}."} for title in titles]}
        )
        self.igdb.return_value += [
            {"id": 5, "name": "Already playing"},
            *[
                {"id": i + 10, "name": f"Pick {i}", "first_release_date": 1704067200, "cover": {"image_id": "cover"}}
                for i in range(1, 7)
            ],
        ]

        response = self.client.get(URL)
        cards = BeautifulSoup(response.content, "html.parser").select("main article")
        self.assertEqual(
            [card.h2.get_text(strip=True) for card in cards], ["Pick 6", "Pick 5", "Pick 4", "Pick 3", "Pick 2"]
        )
        for i, card in zip(range(6, 1, -1), cards):
            self.assertIn(f"Reason for Pick {i}.", card.get_text())
            self.assertIn("2024", card.get_text())
            self.assertIn("cover.jpg", card.img["src"])
            self.assertEqual(card.h2.a["href"], f"/{i + 10}/")
        self.assertNotIn("Ignored", self.igdb.call_args.args[0])
        self.igdb.assert_called_once()
        self.assertEqual(
            json.loads(self.create.call_args.kwargs["input"]),
            {"rated": [["Rated 2", 2020, 5], ["Rated 3", 2020, 4], ["Rated 1", 2020, 3]], "backlog": ["Backlog game"]},
        )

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
