# Project layout

```
team-5/
├── Procfile                   ← Heroku web and release commands
├── compose.yaml               ← local Redis for development
├── binge_and_bosses/          ← the Django project; run manage.py commands from here
│   ├── manage.py
│   ├── binge_and_bosses/      ← settings, top-level URLs, and the middleware that keeps signed-in pages out of the browser cache
│   ├── templates/base.html    ← shared page layout (Bootstrap), the top bar with the search box, and the AI loading panel; new pages extend it
│   ├── static/js/             ← search.js (search box, AI loading panel), theme.js (light/dark theme)
│   ├── behave.ini             ← skips @wip scenarios by default
│   ├── features/              ← one .feature file per story; steps in steps/, fake IGDB and OpenAI in environment.py
│   ├── authentication/        ← accounts: custom User model, sign-up, log-in, password reset
│   │   ├── models.py          ← User (settings.AUTH_USER_MODEL): ASCII usernames, reserved names, one account per email
│   │   ├── validators.py      ← reserved usernames (admin, staff, support, …)
│   │   ├── forms.py           ← SignupForm, LoginForm and the password reset forms (Bootstrap-styled)
│   │   ├── views.py           ← signup view and the lockout page; log-in, log-out and reset come from Django
│   │   └── templates/registration/  ← login, sign-up and password reset pages and email
│   ├── profiles/              ← Settings pages: change username (needs your password), password and avatar
│   │   └── custom_validators.py ← checks avatar uploads and re-encodes them as PNG
│   ├── friends/               ← friend requests, friend activity and blocking (Friendship and Block models)
│   └── games/                 ← the "games" app
│       ├── models.py          ← Game metadata and Catalog library entries (status, rating, review)
│       ├── forms.py           ← ReviewForm validates the play status and the optional rating and review
│       ├── views.py           ← home, library, search, game, platform and recommendation views
│       ├── igdb_client.py     ← every IGDB call: search, game and platform details, title lookups; caches results in Redis
│       ├── describe.py        ← search by description: an OpenAI model suggests games, IGDB confirms them
│       ├── recommend.py       ← recommendations from a player's ratings and backlog
│       ├── catalog.py         ← find_game shows a game without saving it; get_or_import saves it when a player adds it
│       ├── limits.py          ← per-visitor rate limits (429 page past the limit)
│       ├── templates/games/   ← page templates, plus _search_card and _platform_tags shared by search and recommendations
│       ├── static/games/      ← landing.css (shared by the game pages), js/details.js (review character count)
│       ├── migrations/        ← committed; never delete or edit by hand
│       └── tests.py, test_*.py
├── .github/
│   ├── workflows/ci.yaml      ← unit tests, Behave, coverage, Ruff lint, a production start check, and the Heroku deploy
│   ├── workflows/labeler.yml  ← path labels on PRs (rules in labeler.yml)
│   ├── pull_request_template.md, dependabot.yml, release.yml
│   └── scripts/               ← the deploy job's smoke test and rollback scripts, and their tests
├── AGENTS.md                  ← team conventions, also read by the Codex review bot
├── docs/                      ← you are here
├── pyproject.toml             ← the packages we depend on (edit with `uv add`), Ruff rules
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

Search, game and platform pages fetch IGDB data through `games/igdb_client.py`, which gets and caches the Twitch access token IGDB needs. Opening a game page shows IGDB's data without saving it. Adding a game to a library imports its metadata into `Game` through `games/catalog.py`. The library stores each player's saved games as `Catalog` entries, with their status, rating and review. The game page shows everyone's ratings and reviews; library owners can save their own through `ReviewForm`.

Pages that call IGDB or OpenAI, or that say whether a username exists, are limited per visitor (IP address) with `games/limits.py`, so a script can't use up the site's IGDB rate limit or OpenAI budget. Each visitor gets, per minute: 30 title searches and 10 searches by description (empty searches don't count), 60 game and platform pages together, 10 recommendation pages, 10 sign-up submissions, and 20 friend requests, blocks and unblocks together. The limits are on by default when `DEBUG=False` (`RATE_LIMIT_ENABLED` overrides that).

## Pages
| URL | Name | What it is |
| --- | --- | --- |
| `/` | `index` | Visitors get the landing page: what the app does, an example library, Sign up and Log in. Players get their home page: library stats, games popular with other players that they don't have yet, and recently added games. Makes no IGDB calls. |
| `/search/?q=title` | `game_search` | Search IGDB by title (main games, remakes, remasters, ports and expansions; no mods or alternate editions). Pages through up to 500 matches, best known first, 10 per page (`&per_page=` 25, 50 or 100), with cover, score, summary, genres and platform tags, and marks games already in your library. If IGDB fails, a signed-in player sees their last results for the same search (kept in the session). With `&mode=describe`, searches by description instead (see [Search by description](#search-by-description)). Tabs switch the same query between the two. The search box is in the top bar on every page. No login required. |
| `/<int:game_id>/` | `game_details` | Details for an IGDB game ID: cover, facts, the IGDB score and our players' average, everyone's reviews, and the player's own status, rating and review. No login required. |
| `/platforms/<int:platform_id>/` | `platform_details` | An IGDB platform: type, maker, versions with release dates and hardware, official sites, and its 12 most popular games. Linked from platform tags on search and recommendation cards. No login required. |
| `/library/` | `library` | The user's saved games, statuses and ratings. `?sort=recent` (default), `title` or `rating` (unrated last). Requires login. |
| `/recommendations/` | `recommendations` | Up to 10 picks at a time, each with a reason (see [Recommendations](#recommendations)). Requires login; players with fewer than three ratings are asked to rate more first. |
| `/<int:game_id>/add/` | `add_to_library` | Add an IGDB game to the user's library. POST and login required. |
| `/<int:game_id>/remove/` | `remove_from_library` | Remove a game from the user's library. POST and login required. |
| `/<int:game_id>/review/` | `save_review` | Save the user's play status, rating and review. POST, login and a library entry required. |
| `/friends/…` | `friends:…` | Friends, requests, activity and blocking (see [Friends](#friends)). |
| `/profiles/settings/username/`, `password/`, `change_avatar/` | `profiles:change_username`, `profiles:change_password`, `profiles:change_avatar` | Settings pages. Requires login. |
| `/accounts/signup/` | `signup` | Sign-up. Logs the new user in and goes to the library. |
| `/accounts/login/` | `login` | Log-in. Goes to the library, or to a safe `?next=` page if set. |
| `/accounts/logout/` | `logout` | Log-out. Must be a POST (a form with `{% csrf_token %}`), not a link. Goes to the login page. |
| `/accounts/password_reset/` | `password_reset` | Request a reset link by email; the same answer whether or not the email is registered. Then `password_reset_done`, the emailed link `/accounts/reset/<uidb64>/<token>/` (`password_reset_confirm`, valid for one hour and once), and `/accounts/reset/done/` (`password_reset_complete`). |
| `DJANGO_ADMIN_URL` (default `/admin/`) | | Django admin. Production uses a different path; ask the team for it. |

Use the name in code and templates (`reverse("library")`, `{% url 'login' %}`) rather than writing the URL out. The redirects after logging in and out are set by `LOGIN_REDIRECT_URL` and `LOGOUT_REDIRECT_URL` in `settings.py`.

## Templates
`templates/base.html` holds the page skeleton, Bootstrap and the top bar. A page extends it and fills in its blocks:

```django
{% extends "base.html" %}
{% block title %}Library | Binge and Bosses{% endblock %}
{% block content %}
    <h1>...</h1>
{% endblock %}
```

Put JavaScript in static files, not inline `<script>` blocks or `onclick=""` attributes: the Content Security Policy blocks inline scripts (see [Deployment](deployment.md)).

## Users
Always refer to the user model as `settings.AUTH_USER_MODEL` (in model fields) or `get_user_model()` (in code), never `django.contrib.auth.models.User`. We use our own `authentication.User`, so Django's built-in one isn't the one in the database.

Sign-up asks for a username, email and password. Usernames must be ASCII (so `аlice` with a Cyrillic "а" can't pass as `alice`), and names like `admin`, `staff` and `support` are reserved. A database constraint allows one account per email in any capitalization. A taken username or email gets one generic message, "Unable to create an account with the provided information", so the page doesn't say which one is registered. Login shows "Invalid username or password." for both an unknown username and a wrong password, and 10 failed attempts for a username from one IP address lock it out for 15 minutes (django-axes). Changing your username needs your current password.

## Adding a new app
Django apps group one area of the site (games, accounts, friends, …). From the repository root, for a new app called `reviews`:

```bash
cd binge_and_bosses
uv run python manage.py startapp reviews
```

Then add it to `INSTALLED_APPS` in `settings.py`. `startapp` doesn't create a `urls.py`, so create `reviews/urls.py` with a `urlpatterns` list (copy `games/urls.py`), and `include()` it from `binge_and_bosses/urls.py`.

## Settings come from the environment
`settings.py` reads these from `binge_and_bosses/.env` locally, or from Heroku's config vars in production. [Deployment](deployment.md) lists the production-only ones (database, email, Cloudinary, admin path).

| Variable | Default | What it does |
| --- | --- | --- |
| `SECRET_KEY` | none (required) | Django's signing key. Never commit it. |
| `IGDB_CLIENT_ID` | none (required) | Client ID of a Twitch developer app, used for IGDB. Required even to start Django. Tests and CI use the dummy value `test-id`. |
| `IGDB_CLIENT_SECRET` | none (required) | That app's Client Secret. Required even to start Django. Tests and CI use the dummy value `test-secret`; real searches need working credentials. |
| `DEBUG` | `False` | Set `DEBUG=True` in your local `.env` to get error pages, static files and emails printed to the console while developing. Never `True` in production. |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hostnames the site answers to. |
| `CSRF_TRUSTED_ORIGINS` | empty | Origins allowed to submit forms (needed for the production URL). |
| `DATABASE_URL` | empty → local SQLite | A Postgres connection URL. Leave it unset locally and in tests. |
| `REDIS_URL` | empty → localhost when `DEBUG=True` | The Redis cache. Required when `DEBUG=False`. |
| `OPENAI_API_KEY` | empty | OpenAI key for search by description and Recommendations. Without it, those pages show an error; everything else works. |
| `OPENAI_MODEL` | `gpt-6-luna` | The OpenAI model those features use. |
| `RATE_LIMIT_ENABLED` | on when `DEBUG=False` | The per-visitor limits above. |
| `CSP_REPORT_ONLY` | `False` | `True` switches the Content Security Policy to report-only. |

## Search by description

A player can describe the game they want ("zelda but darker", "a cozy co-op farming game on Switch") instead of typing its title. `games/describe.py` sends the description to an OpenAI model with a strict JSON schema. The model suggests up to 12 games by title and release year, plus up to four short tags for what it understood. `igdb_client.find_titles` then looks the titles up in one IGDB query, so every result is a real IGDB game:

- Titles match exactly, ignoring case and curly quotes. Titles IGDB doesn't have are left out. When several games share a title, the one from the suggested year wins, else the best-known one.
- Results keep the model's order, best match first, up to ten. Each description's results are cached for an hour, so repeating a search doesn't call the model again.
- The prompt asks the model to list games from a named series ("zelda"), and to leave the named game and its series out of a comparison ("games like zelda", "hades but shorter").
- The page shows the model's tags as pills above the results.

We first had the model pick IGDB genres, themes, game modes and platforms, but those lists can't say "third-person", "shorter" or "darker", so those searches came back wrong.

## Recommendations

`games/recommend.py` sends the player's rated games (up to 20, highest rated first) and their 10 most recently added Not Started games to the same OpenAI setup as search by description. The model suggests up to 30 games, each with a one-sentence reason that names a rated game when it can. IGDB confirms the titles in one query, and games already in the player's library are left out, so every pick is a real IGDB game the player doesn't have.

The page shows up to 10 picks with the same cards as search results, plus the reason. **Load more results** (`?count=20`, up to 50) adds up to 10 more. When the cached picks run out, the next model call lists the titles it already suggested as excluded. Picks are cached per player for an hour, keyed on their ratings and backlog, so a new rating gets new picks. While the model works, the top bar's AI loading panel shows what's happening.

## Friends

The `friends/` app owns `Friendship` and `Block`. A `Friendship` has a sender, a recipient, an accepted flag, and an optional decline timestamp.

- A pending request becomes a mutual friendship when the recipient accepts it. Database constraints reject self-requests and duplicate pairs in either direction. Usernames are matched exactly.
- Declining hides the request and starts a 7-day wait before the sender can send another. The player who declined can send a request the other way at any time.
- Cancelling a pending request or removing a friendship deletes the record, so either player can send a new request right away.
- Blocking deletes any friendship or request between the two players and stops requests in both directions until the blocker unblocks. If both players block each other, both have to unblock. Send and block lock the same user row, so a request sent while the other player blocks can't be left behind.
- Friend activity shows accepted friends' games marked Playing, with a link to each game that has an IGDB ID.

| URL | Name | Behavior |
| --- | --- | --- |
| `/friends/` | `friends:index` | Friends, friend activity, incoming and sent requests, blocked players, and the add-a-friend form. |
| `/friends/send/` | `friends:send` | Send a request to a username. During a cooldown, the page shows when the sender can try again. Blocked pairs can't send. |
| `/friends/<pk>/accept/` | `friends:accept` | Only the recipient can accept a pending request. |
| `/friends/<pk>/decline/` | `friends:decline` | Only the recipient can decline a pending request. |
| `/friends/<pk>/cancel/` | `friends:cancel` | Only the sender can cancel a pending request. |
| `/friends/<pk>/remove/` | `friends:remove` | Either participant can remove an accepted friendship. |
| `/friends/block/<user_id>/` | `friends:block` | Block a player and remove any friendship or pending request with them. |
| `/friends/unblock/<user_id>/` | `friends:unblock` | Remove the signed-in player's block on that player. |

All of them require login, and every action requires a POST with a CSRF token. Missing or no-longer-actionable requests return 404.
