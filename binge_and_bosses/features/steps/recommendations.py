import json
from unittest.mock import patch

from behave import given, then, when
from bs4 import BeautifulSoup
from django.test import override_settings
from django.urls import reverse

from games.models import Catalog, Game

REASON = "Catch and train a team like you did in Pokemon Yellow."
MISSING_TITLE = "Pokemon Rainbow Deluxe"


def prepare(context, count, *, missing=False):
    for title in ["Pokemon Yellow", "Pokemon Gold", "Pokemon Crystal"][:count]:
        game = Game.objects.create(game_title=title, game_rating=4)
        Catalog.objects.create(user=context.user, games=game, rating=4)

    settings = override_settings(
        OPENAI_API_KEY="test-key",
        CACHES={
            "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": context.scenario.name}
        },
    )
    settings.enable()
    context.add_cleanup(settings.disable)

    game = context.fake_games[1]
    picks = [{"title": game["name"], "year": 1996, "reason": REASON}]
    if missing:
        picks.insert(0, {"title": MISSING_TITLE, "year": 1996, "reason": "A made-up game."})
    openai = patch("games.describe.OpenAI")
    openai.start().return_value.responses.create.return_value.output_text = json.dumps({"games": picks})
    context.add_cleanup(openai.stop)
    igdb = patch("games.igdb_client._query", return_value=[{"id": game["id"], "name": game["name"]}])
    igdb.start()
    context.add_cleanup(igdb.stop)


@given("I have rated at least 3 games")
def enough_ratings(context):
    prepare(context, 3)


@given("I have rated fewer than 3 games")
def too_few_ratings(context):
    prepare(context, 2)


@given("the AI suggests a title that is not in IGDB")
def missing_pick(context):
    prepare(context, 3, missing=True)


@when("I open Recommendations")
@when("results are prepared")
def open_recommendations(context):
    context.response = context.test.client.get(reverse("recommendations"))


@then("I see up to 10 picks, each with a written reason")
@then("that title is dropped before I see it")
def see_picks(context):
    context.test.assertEqual(context.response.status_code, 200)
    cards = BeautifulSoup(context.response.content, "html.parser").select("main article")
    context.test.assertEqual(len(cards), 1)
    context.test.assertIn(context.fake_games[1]["name"], cards[0].h2.get_text())
    context.test.assertIn(REASON, cards[0].get_text())
    context.test.assertNotContains(context.response, MISSING_TITLE)


@given("a recommendation is shown")
def shown_pick(context):
    prepare(context, 3)
    open_recommendations(context)


@when("I click it")
def click_pick(context):
    link = BeautifulSoup(context.response.content, "html.parser").select_one("main article h2 a")
    context.response = context.test.client.get(link["href"])


@then("it opens a real game detail page")
def details_page(context):
    context.test.assertTemplateUsed(context.response, "games/details.html")
    context.test.assertContains(context.response, context.fake_games[1]["name"])


@then("I am prompted to rate more games first")
def rate_prompt(context):
    context.test.assertContains(context.response, "Rate 1 more game")
