from unittest.mock import Mock, patch

from behave import then, when
from bs4 import BeautifulSoup
from django.test import override_settings


@when("I click a game's platform")
def click_platform(context):
    page = BeautifulSoup(context.response.content, "html.parser")
    link = page.select_one("article a.search-platform")
    context.test.assertIsNotNone(link, "No platform link in the search results")
    context.test.assertEqual(link.get_text(strip=True), "Game Boy")
    context.test.assertEqual(link["href"], "/platforms/33/")

    token = Mock()
    token.json.return_value = {"access_token": "fake-igdb-token", "expires_in": 3600}
    platform = Mock(status_code=200)
    platform.json.return_value = [{"id": 33, "name": "Game Boy", "summary": "A handheld console from Nintendo."}]
    with (
        override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}),
        patch("games.igdb_client.requests.post", side_effect=[token, platform]),
    ):
        context.response = context.test.client.get(link["href"])


@then("I see that platform's details")
def see_platform_details(context):
    context.test.assertContains(context.response, "<h1>Game Boy</h1>", html=True)
    context.test.assertContains(context.response, "A handheld console from Nintendo.")
