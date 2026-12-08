# Project layout

```
team-5/
├── Procfile                   ← Heroku web and release commands
├── binge_and_bosses/          ← the Django project; run manage.py commands from here
│   ├── manage.py
│   ├── binge_and_bosses/      ← project settings and top-level URLs
│   │   ├── settings.py
│   │   └── urls.py
│   ├── templates/base.html    ← shared page layout (Bootstrap) and the top bar with the search box; new pages extend it
│   ├── behave.ini             ← skips @wip scenarios by default
│   ├── features/              ← landing, account, search, details, library, play status, rating, review and password reset scenarios; steps in steps/
│   ├── authentication/        ← accounts: custom User model, sign-up, log-in
│   │   ├── models.py          ← User (settings.AUTH_USER_MODEL)
│   │   ├── forms.py           ← SignupForm, LoginForm (Bootstrap-styled)
│   │   ├── views.py           ← signup view; log-in/out come from Django
│   │   ├── urls.py            ← everything under /accounts/
│   │   ├── static/authentication/css/
│   │   └── templates/registration/  ← login.html, signup.html
│   └── games/                 ← the "games" app
│       ├── models.py          ← Game metadata and Catalog library entries (status, rating, review)
│       ├── forms.py           ← ReviewForm validates the optional rating and review
│       ├── views.py           ← home, library, IGDB search and details views
│       ├── igdb_client.py     ← search_game and get_game_details call IGDB; find_titles looks up the games search by description suggests
│       ├── describe.py        ← search by description: an OpenAI model suggests games, IGDB confirms them
│       ├── catalog.py         ← find_game shows a game without saving it; get_or_import saves it when a player adds it
│       ├── limits.py          ← per-visitor limits on searches and game pages (429 page past the limit)
│       ├── urls.py
│       ├── templates/games/   ← index.html (visitor landing page), home.html (player home page), library.html, search.html, details.html, plus _cover/_stars partials
│       ├── static/games/css/  ← landing.css (shared by the landing, home, library, search and game pages)
│       ├── static/games/js/   ← details.js (review character count)
│       ├── migrations/        ← committed; never delete or edit by hand
│       └── tests.py
├── .github/
│   ├── workflows/ci.yaml          ← unit tests + Behave + coverage on every push and PR
│   └── scripts/                   ← the deploy job's smoke test and rollback scripts, and their tests
├── docs/                      ← you are here
├── pyproject.toml             ← the packages we depend on (edit with `uv add`)
├── uv.lock                    ← exact pinned versions of every package; commit it
├── .python-version            ← Python version (3.12)
└── README.md                  ← setup, running, adding packages, AI usage log
```

## How a page gets to the browser
Using the home page as the example:

1. `binge_and_bosses/urls.py` sends `/` to the games app's `urls.py`.
2. `games/urls.py` sends `""` to `views.index`.
3. `views.index` renders `games/index.html`, the landing page, for visitors. For a logged-in player it reads their library from `Catalog` and renders `games/home.html` instead.
4. The template shows different buttons to visitors and logged-in players (`user.is_authenticated`).

New features follow the same path: URL → view → model → template.

Search and details fetch IGDB data through `games/igdb_client.py`, which gets and caches the Twitch access token IGDB needs. Opening a game page shows IGDB's data without saving it. Adding a game to a library imports its metadata into `Game` through `games/catalog.py`. Searches and game pages are limited per visitor (IP address) in `games/limits.py`, so a script can't use up the site's IGDB rate limit or OpenAI budget. Each visitor gets 30 title searches, 10 searches by description, and 60 game pages a minute. The library stores each player's saved games as `Catalog` entries, with their status, rating and review. The game page shows everyone's ratings and reviews; library owners can save their own through `ReviewForm`.

## Pages
| URL | Name | What it is |
| --- | --- | --- |
| `/` | `index` | Visitors get the landing page: what the app does, an example library, Sign up and Log in. Players get their home page: library stats, games popular with other players that they don't have yet, and recently added games. Makes no IGDB calls. |
| `/search/?q=title` | `game_search` | Search IGDB by title (main games, remakes, remasters, ports and expansions; no mods or alternate editions); shows up to five results with their release year, and marks games already in your library. If IGDB fails, shows this visitor's last results for the same search (kept in the session). With `&mode=describe`, searches by description instead: up to ten games, plus what the search looked for (see [Search by description](#search-by-description)). Tabs switch the same query between the two. The search box is in the top bar on every page (`base.html`, `static/js/search.js`). No login required. |
| `/<int:game_id>/` | `game_details` | Details for an IGDB game ID: cover, facts, the IGDB score and our players' average, everyone's reviews, and the player's own status, rating and review. If IGDB fails, goes back to the search results with an error when opened from a search, otherwise shows the error on this page. No login required. |
| `/platforms/<int:platform_id>/` | `platform_details` | IGDB platform details, linked from search results. Shares the per-visitor rate limit for game details. No login required. |
| `/library/` | `library` | The user's saved games, statuses and ratings. `?sort=recent` (default), `title` or `rating` (unrated last). Requires login. |
| `/recommendations/` | `recommendations` | Up to five IGDB games with a reason for each pick. Requires login and at least three ratings to get picks. |
| `/<int:game_id>/add/` | `add_to_library` | Add an IGDB game to the user's library. POST and login required. |
| `/<int:game_id>/remove/` | `remove_from_library` | Remove a game from the user's library. POST and login required. |
| `/<int:game_id>/review/` | `save_review` | Save the user's rating and review. POST, login and a library entry required. |
| `/accounts/signup/` | `signup` | Sign-up. Logs the new user in and goes to the library. |
| `/accounts/login/` | `login` | Log-in. Goes to the library, or to `?next=` if set. |
| `/accounts/logout/` | `logout` | Log-out. Must be a POST (a form with `{% csrf_token %}`), not a link. Goes to the login page. |
| `/admin/` | | Django admin |

Use the name in code and templates (`reverse("library")`, `{% url 'login' %}`) rather than writing the URL out. The redirects after logging in and out are set by `LOGIN_REDIRECT_URL` and `LOGOUT_REDIRECT_URL` in `settings.py`.

## Templates
`templates/base.html` holds the page skeleton and Bootstrap. A page extends it and fills in its blocks:

```django
{% extends "base.html" %}
{% block title %}Library | Binge and Bosses{% endblock %}
{% block content %}
    <h1>...</h1>
{% endblock %}
```

Every page uses it, and it holds the shared nav bar (#59, PR #67).

## Users
Always refer to the user model as `settings.AUTH_USER_MODEL` (in model fields) or `get_user_model()` (in code), never `django.contrib.auth.models.User`. We use our own `authentication.User`, so Django's built-in one isn't the one in the database.

Sign-up asks for a username, email and password. It rejects a taken username or email with one generic message, "Unable to create an account with those details. Try logging in or resetting your password.", so the page doesn't reveal which one is registered (#62). Login uses a username and shows "Invalid username or password." for both an unknown username and a wrong password (#61).

## Adding a new app
Django apps group one area of the site (games, accounts, reviews, …). From the repository root, for a new app called `reviews`:

```bash
cd binge_and_bosses
uv run python manage.py startapp reviews
```

Then add it to `INSTALLED_APPS` in `settings.py`. `startapp` doesn't create a `urls.py`, so create `reviews/urls.py` with a `urlpatterns` list (copy `games/urls.py`), and `include()` it from `binge_and_bosses/urls.py`.

## Settings come from the environment
`settings.py` reads these from `binge_and_bosses/.env` locally, or from Heroku's config vars in production:

| Variable | Default | What it does |
| --- | --- | --- |
| `SECRET_KEY` | none (required) | Django's signing key. Never commit it. |
| `IGDB_CLIENT_ID` | none (required) | Client ID of a Twitch developer app, used for IGDB. Required even to start Django. Tests and CI use the dummy value `test-id`. |
| `IGDB_CLIENT_SECRET` | none (required) | That app's Client Secret. Required even to start Django. Tests and CI use the dummy value `test-secret`; real searches need working credentials. |
| `DEBUG` | `False` | Set `DEBUG=True` in your local `.env` to get error pages and static files while developing. Never `True` in production. |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hostnames the site answers to. |
| `CSRF_TRUSTED_ORIGINS` | empty | Origins allowed to submit forms (needed for the production URL). |
| `DATABASE_URL` | empty → local SQLite | A Postgres connection URL. Leave it unset locally and in tests. |
| `OPENAI_API_KEY` | empty | OpenAI key for search by description. Without it, describe searches show an error; title search still works. |
| `OPENAI_MODEL` | `gpt-6-luna` | The OpenAI model search by description uses. |

## Search by description

A player can describe the game they want ("zelda but darker", "a cozy co-op farming game on Switch") instead of typing its title. `games/describe.py` sends the description to an OpenAI model with a strict JSON schema. The model suggests up to 12 games by title and release year, plus up to four short tags for what it understood. `igdb_client.find_titles` then looks the titles up in one IGDB query, so every result is a real IGDB game:

- Titles match exactly, ignoring case and curly quotes. Titles IGDB doesn't have are left out. When several games share a title, the one from the suggested year wins.
- Results keep the model's order, best match first, up to ten. Each description's results are cached for an hour, so repeating a search doesn't call the model again.
- Naming a game or series ("zelda") lists games from it. A comparison ("games like zelda", "hades but shorter") lists other games, never the named one or its series.
- The page shows the model's tags as pills above the results.

We first had the model pick IGDB genres, themes, game modes and platforms, but those lists can't say "third-person", "shorter" or "darker", so those searches came back wrong.

## Friends

The `friends/` app owns `Friendship`. Each record has a sender, a recipient, an accepted flag, and an optional decline timestamp.
A pending record becomes a mutual friendship when the recipient accepts it.
Database constraints reject self-requests and duplicate pairs in either direction.
Declining hides the request and starts a seven-day cooldown for the sender. The player who declined can send a request in the other direction at any time.
Cancelling a pending request or removing a friendship deletes the record, so either player can send a new request right away.
A request in the opposite direction stays pending until the recipient explicitly accepts.
Usernames are matched exactly, consistent with account login, and surrounding whitespace is stripped.

Story 15 (#139) adds `Block`, which records who blocked whom. Blocking deletes any
friendship or pending request between the two players and stops requests in both
directions. Each player sees the blocks they created and can remove them. If both
players block each other, both have to unblock before either can send a request.

| URL | Name | Behavior |
| --- | --- | --- |
| `/friends/` | `friends:index` | Login required; accepted friends, incoming requests, sent requests, the player's blocks, and username form. |
| `/friends/send/` | `friends:send` | Send a request to a username. During a cooldown, the page shows when the sender can try again. Blocked pairs can't send. |
| `/friends/<pk>/accept/` | `friends:accept` | Only the recipient can accept a pending request. |
| `/friends/<pk>/decline/` | `friends:decline` | Only the recipient can decline a pending request. |
| `/friends/<pk>/cancel/` | `friends:cancel` | Only the sender can cancel a pending request. |
| `/friends/<pk>/remove/` | `friends:remove` | Either participant can remove an accepted friendship. |
| `/friends/block/<user_id>/` | `friends:block` | Block a player and remove any friendship or pending request with them. |
| `/friends/unblock/<user_id>/` | `friends:unblock` | Remove the signed-in player's block on that player. |

All actions require login, POST, and CSRF protection. Other users' requests are not
exposed in the inbox. Missing or no-longer-actionable requests return 404.
The page reuses `base.html` and profile avatars, with an initial fallback for users
without an avatar or profile. No new dependencies are required.

Friend activity (#18) appears on the same page using saved `Catalog` entries
marked Playing. It selects accepted friends in either direction and shows each
player's current game titles, linking to game details when an IGDB ID is available.
Activity excludes pending and declined requests, strangers, the viewer's own games, and other statuses.
Removing a friendship or changing a game's status updates activity on the next page
load. With no activity, the section links to the add-friend form. No external API
calls, new models or migrations are needed.
