# Testing

The course grades tests every sprint: new features need tests, and coverage must stay at **80% or higher**. CI fails the build below 80%.

## Running the tests
From the `binge_and_bosses/` folder (the one with `manage.py`), install the locked packages and set test-only values:

```bash
uv sync --locked
export SECRET_KEY=ci-only-not-a-real-key DEBUG=True IGDB_CLIENT_ID=test-id IGDB_CLIENT_SECRET=test-secret
unset DATABASE_URL
uv run --locked python manage.py test
```

Run tests from `binge_and_bosses/`, where Django can find the apps' tests. Running from the repo root can fail or find no tests.

Django creates a temporary test database and deletes it afterward, so tests never touch your `db.sqlite3` or production. Leave `DATABASE_URL` unset when you run tests.

## Behave scenarios
Behave is on `main` (#63). From the same folder and with the same test environment:

```bash
uv run --locked python manage.py behave --simple
```

`--simple` uses Django's test client, with no browser or server. The scenarios in `features/` cover the landing page, sign-up, login, logout, search, game details, adding to the library, play status, ratings, reviews and password reset. They check the same "Invalid username or password." message for an unknown username and a wrong password.

`behave.ini` skips scenarios tagged `@wip` by default. Each has an issue comment. To include only those scenarios:

```bash
uv run --locked python manage.py behave --simple --tags=@wip
```

`features/environment.py` makes every scenario send password reset emails right away instead of in a background thread, so steps can read them from Django's `mail.outbox`.

No scenarios are tagged `@wip` right now. The duplicate-email scenario runs since #62 was fixed (#66, #71).

Add each new feature's scenarios in the same PR. Check `features/steps/common.py` for shared steps first. The [design](design/behave.md) records the original plan.

## Checking coverage locally
From `binge_and_bosses/`, with the test environment above, run both suites. This is what CI runs (`coverage` is a dev dependency):

```bash
uv run --locked coverage run manage.py test
uv run --locked coverage run --append manage.py behave --simple
uv run --locked coverage report -m --fail-under=80
```

`report -m` lists the line numbers in each file that neither suite ran. Those are what to test next. CI also checks that Django starts the way production does: without dev packages and with `DEBUG=False`. It runs `manage.py check` and `collectstatic --dry-run`, so a setting that production needs but CI doesn't set fails CI instead of the Heroku build. Production has no dev packages, so `settings.py` only adds `behave_django` when it's installed.

## Cache isolation

IGDB client unit tests override the cache with Django's local-memory backend, so tests do not require Docker or clear the running app's Redis cache. Use the Redis and Django connection checks in the README to verify the real container separately.

`games/test_cache_settings.py` loads settings with fake environment values, without reading `.env` or contacting Redis. It covers required production URLs, the local debug fallback, TLS verification by default, the explicit Heroku self-signed certificate option, and keeping TLS options off non-TLS connections.

## Tests that use IGDB
Tests must use fake IGDB responses and never call the real API. `games/tests.py` patches `games.igdb_client.requests.post` for client tests (both the Twitch token request and the IGDB query go through it), `games.views.search_game` for search view tests and `games.catalog.get_game_details` for game details. Behave scenarios tagged `@fake_igdb` get fake IGDB answers from `features/environment.py`; steps change them through `context.search_game` and `context.get_game_details`. The dummy `IGDB_CLIENT_ID` and `IGDB_CLIENT_SECRET` values satisfy settings; they aren't working credentials.

Tests never call OpenAI either. `games/test_describe.py` patches `games.describe.OpenAI` and `igdb_client.find_titles` (or IGDB's `_query` to test `find_titles` itself), and patches `games.views.search_by_description` for the search page. Behave scenarios tagged `@fake_igdb` also get a fake `context.search_by_description`. `OPENAI_API_KEY` can stay unset when running the tests.

## Writing a test
Tests live in each app's `tests.py`. Each test is a method whose name starts with `test_`. [games/tests.py](../binge_and_bosses/games/tests.py) is a short example:

```python
class LandingPageTests(TestCase):
    def test_visitor_sees_what_the_app_is_for(self):
        response = self.client.get(reverse("index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "One save file for")
```

- `TestCase` gives each test a fresh, empty database.
- `self.client.get("/")` requests a page like a browser would, without running the server.
- Test what a user would notice (the page shows X, the form rejects Y), not how the code does it internally.

## TDD
The course asks us to write tests first:

1. Write a test for the behavior you're about to build. Run it and watch it fail.
2. Write just enough code to make it pass.
3. Clean up the code with the test still passing.

Watching it fail first proves the test can catch a bug.

Linting isn't part of CI yet (#36, Sprint 3).

## Friend requests

The Story 10 tests live in `friends/tests.py` and `features/friend_requests.feature`.
The initial test run failed with `ModuleNotFoundError: friends.models` before the
model and views were implemented. The focused implementation run passed all 10
unit tests and all five new Behave scenarios.

```bash
uv run --locked python manage.py test friends
uv run --locked python manage.py behave --simple --name 'Send a request|Unknown username|^Accept$|^Decline$|Remove a friend'
```

The tests cover the mutual friends list, incoming-request privacy, invalid users,
self/duplicate/reverse requests, recipient-only acceptance and decline, removal by
either friend, stale IDs, login/POST/CSRF enforcement, and database constraints.
Activity visibility after removal must also be tested when #18 adds the activity feed.

Full validation after implementation passed: 186 unit tests, all 42 Behave
scenarios, 99% combined coverage (80% required), `makemigrations --check --dry-run`,
and `manage.py check` both normally and in a separate `uv --no-dev` environment.
These runs used temporary test databases; the local development database was not migrated.


## Friend activity (Story 11 / #18)

`friends.tests.FriendActivityTests` covers games from accepted friends in both
directions, multiple games, detail links, the no-activity prompt, exclusion of
pending requests/strangers/self/other statuses, removal by either friend, status
changes, and games without IGDB IDs. `features/friend_activity.feature` covers
playing friends, no friends, and friends who are not playing.

Test-first record: `python manage.py test friends.tests.FriendActivityTests --noinput`
initially failed because the activity query used `accepted` before the friendship
loop populated it. After moving the query and adding the template section,
`python manage.py test friends --noinput` passed all 16 tests. Behave's first run
caught missing unique emails in the new test fixtures; those fixtures were corrected.
All test commands use the locked repository virtual environment and test-only
settings, with an empty `DATABASE_URL` to avoid the development or production database.
