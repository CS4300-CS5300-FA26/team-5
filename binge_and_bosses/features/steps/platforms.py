from unittest.mock import Mock, patch

from behave import given, then, when
from bs4 import BeautifulSoup
from django.test import override_settings

from games.igdb_client import API_URL, PLATFORMS_URL, TOKEN_URL


@when("I click a game's platform")
def click_platform(context):
    page = BeautifulSoup(context.response.content, "html.parser")
    link = page.select_one("article a.search-platform")
    context.test.assertIsNotNone(link, "No platform link in the search results")
    context.test.assertEqual(link.get_text(strip=True), "Game Boy")
    context.test.assertEqual(link["href"], "/platforms/33/")

    open_platform_page(
        context, link["href"], {"id": 33, "name": "Game Boy", "summary": "A handheld console from Nintendo."}
    )


def open_platform_page(context, href, data):
    token = Mock()
    token.json.return_value = {"access_token": "fake-igdb-token", "expires_in": 3600}
    platform = Mock(status_code=200)
    platform.json.return_value = [data]
    games = Mock(status_code=200)
    games.json.return_value = [{"id": 1561, "name": "Pokemon Red", "cover": {"image_id": "pokemon-red"}}]
    responses = {TOKEN_URL: token, PLATFORMS_URL: platform, API_URL: games}
    with (
        override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}),
        patch("games.igdb_client.requests.post", side_effect=lambda url, **kwargs: responses[url]),
    ):
        context.response = context.test.client.get(href)


@then("I see that platform's details")
def see_platform_details(context):
    context.test.assertContains(context.response, "<h1>Game Boy</h1>", html=True)
    context.test.assertContains(context.response, "A handheld console from Nintendo.")


@given("the search finds a game with four platforms")
def four_platforms(context):
    game = next(game for game in context.fake_games if game["name"] == "Pokemon Red")
    game["platforms"].extend(
        [
            {"id": 24, "name": "Game Boy Advance"},
            {"id": 37, "name": "Nintendo 3DS"},
            {"id": 130, "name": "Nintendo Switch"},
        ]
    )


@when("I expand the extra platform tags")
def expand_platform_tags(context):
    page = BeautifulSoup(context.response.content, "html.parser")
    disclosure = page.select_one("article details")
    context.test.assertIsNotNone(disclosure, "No extra platform disclosure in the search results")
    context.test.assertFalse(disclosure.has_attr("open"))
    context.test.assertEqual(disclosure.summary.get_text(strip=True), "+1 more")
    context.extra_platforms = disclosure


@when("I open the revealed platform")
def click_extra_platform(context):
    link = context.extra_platforms.select_one("a.search-platform")
    context.test.assertIsNotNone(link)
    context.test.assertEqual(link.get_text(strip=True), "Nintendo Switch")
    context.test.assertEqual(link["href"], "/platforms/130/")
    open_platform_page(context, link["href"], {"id": 130, "name": "Nintendo Switch"})


@then("I see the Nintendo Switch platform page")
def see_switch_platform(context):
    context.test.assertContains(context.response, "<h1>Nintendo Switch</h1>", html=True)


@then("I see popular games on that platform")
def see_popular_games(context):
    page = BeautifulSoup(context.response.content, "html.parser")
    link = page.select_one('section[aria-labelledby="platform-popular-title"] a')
    context.test.assertIsNotNone(link, "No popular game link on the platform page")
    context.test.assertEqual(link.get_text(strip=True), "Pokemon Red")
    context.test.assertEqual(link["href"], "/1561/")
    context.test.assertEqual(link.img["src"], "https://images.igdb.com/igdb/image/upload/t_cover_big/pokemon-red.jpg")
