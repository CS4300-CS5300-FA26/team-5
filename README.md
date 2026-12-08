# Binge & Bosses (Team 5)
CS 4300/5300 Fall 2026 — Team 5 group project

## Team Members:
- Ethan Capehart
- Michael Gonzalez
- Carlos Lucero Ortega
- Ryan Rupakheti
- Laura Baird

## What is Binge & Bosses
Binge & Bosses is a backlog management and social interaction platform geared for gamers who want to do the following:
- Track their backlog of games
- Review games they have played
- See the activity of their friends
- Get game recommendations

The live site is at [bingeandbosses.com](https://bingeandbosses.com).

Watch the 5-minute marketing video on YouTube: [CS4300 Binge and Bosses](https://www.youtube.com/watch?v=nCmLEr0OwYo).

For project layout, pull requests, testing and deployment, see [Team docs](docs/README.md).

## How to run Binge & Bosses
### Step 1. Install uv and the requirements
This project uses [uv](https://docs.astral.sh/uv/) to manage Python and packages. Install it once:
- macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh` (or `brew install uv`)
- Windows: `winget install --id=astral-sh.uv -e`

Then, from the repository root, run:
```bash
uv sync
```
This installs the Python version in `.python-version` (3.12) if you don't have it, and creates `.venv/` with the exact package versions in `uv.lock`. Run commands with `uv run` so they use that environment. In VS Code or PyCharm, set the interpreter to `.venv`.

### Step 2. Create .env file
within `binge_and_bosses/` create a file called `.env` in the same directory as `manage.py`

### Step 3. Add secret key and IGDB credentials
Next, generate a secret key and place it within the `.env` file, with your IGDB credentials, in the format like:
```.env
SECRET_KEY=<SECRET_KEY_HERE>
IGDB_CLIENT_ID=<CLIENT_ID_HERE>
IGDB_CLIENT_SECRET=<CLIENT_SECRET_HERE>
```
Django won't start without all three. IGDB uses Twitch accounts: turn on two-factor login on your Twitch account, register an app at [dev.twitch.tv/console/apps](https://dev.twitch.tv/console/apps) (OAuth Redirect URL `http://localhost`, client type Confidential), and copy its Client ID and a new Client Secret. See [IGDB's getting started guide](https://api-docs.igdb.com/#getting-started). For running tests only, `IGDB_CLIENT_ID=test-id` and `IGDB_CLIENT_SECRET=test-secret` are enough, but searches on the running site need real credentials.

Search by description and Recommendations also need an OpenAI API key (from [platform.openai.com/api-keys](https://platform.openai.com/api-keys)). Without it, the rest of the site still works.
```.env
OPENAI_API_KEY=<OPENAI_API_KEY_HERE>
```

You can generate a secret key by running
```
uv run python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### Step 4. Start Redis with Docker
Install Docker for your platform from [Get Docker](https://docs.docker.com/get-started/get-docker/). On Windows and macOS that's Docker Desktop (on Windows, start it with Linux containers enabled). On Linux you can install [Docker Engine](https://docs.docker.com/engine/install/) with the [Compose plugin](https://docs.docker.com/compose/install/linux/) instead. From the repository root (the folder containing `compose.yaml`):

```bash
docker compose up -d --wait redis
docker compose exec redis redis-cli ping
```

The second command should print `PONG`. Add this to `binge_and_bosses/.env`:

```dotenv
DEBUG=True
REDIS_URL=redis://127.0.0.1:6379/0
```

Django runs on your host and connects to the container through localhost port 6379. Redis is bound to localhost only. Cached searches, game details and tokens are disposable; this container does not persist them after recreation. No custom Dockerfile is needed because Compose uses the official Redis image.

After startup, verify the Django connection from the directory containing `manage.py`:

```bash
uv run python manage.py shell -c "from django.core.cache import cache; cache.set('connection_check', 'connected', timeout=30); print(cache.get('connection_check')); cache.delete('connection_check')"
```

Expected output: `connected`. To stop Redis, run `docker compose stop redis` from the repository root; run `docker compose up -d --wait redis` to start it again. If Django is later containerized on the same Compose network, use `redis://redis:6379/0` inside that container.

### Step 5. Run the server
The first time, and after pulling new migrations, create or update your local database:
```bash
cd binge_and_bosses
uv run python manage.py migrate
```
Then start the server:
```bash
uv run python manage.py runserver
```
With `DEBUG=True`, Django prints emails (such as password reset links) in the terminal instead of sending them.

## How to run the tests
After Steps 1–4 (the tests need `DEBUG=True` from Step 4), run the tests from the `binge_and_bosses/` directory (the one containing `manage.py`):
```bash
cd binge_and_bosses
uv run python manage.py test
```
Django creates a temporary test database and deletes it afterward, so the tests do not change `db.sqlite3`. Leave `DATABASE_URL` unset, and out of `.env`, so the tests use local SQLite; never point tests at the production database.

Note: running `binge_and_bosses/manage.py test` from the repository root finds 0 tests, so `cd` into `binge_and_bosses/` first.

### Behave scenarios
Each story's Gherkin acceptance criteria live in `binge_and_bosses/features/` as a `.feature` file, and the code behind each step is in `features/steps/`. Run them from `binge_and_bosses/`:
```bash
uv run python manage.py behave --simple
```
Like `manage.py test`, this uses a temporary test database. `--simple` runs the scenarios with Django's test client, without a browser.

Scenarios tagged `@wip` describe something the app doesn't do yet, and each one has a comment linking the issue that will fix it. They're skipped by default (`behave.ini`). To run them anyway:
```bash
uv run python manage.py behave --simple --tags=@wip
```

When you build a new feature, add its story's scenarios to `features/` in the same pull request, as part of its tests. Shared steps such as `I see "..."` are in `features/steps/common.py`, so check there before writing a new step. See `docs/design/behave.md` for how the setup works.

CI also checks coverage, counting both the unit tests and the Behave scenarios. To see it locally:
```bash
uv run coverage run manage.py test
uv run coverage run --append manage.py behave --simple
uv run coverage report -m
```

## Linting
Ruff checks the code with its PyLint (`PL`) and Flake8 (`E`, `W`, `F`, `C90`) rules. The rules live in `pyproject.toml` under `[tool.ruff]`. Run it from the repository root:
```bash
uv run ruff check .
```
CI fails on any finding, and on any file that isn't formatted. Run `uv run ruff format .` before you commit to fix the formatting. Findings show up on the PR's changed lines, and the full report is in the `lint` job's summary (and its `ruff-report` artifact). Lines can be up to 119 characters, which is Django's own limit. Ruff skips migrations because Django writes them. If a rule is wrong for a line, add `# noqa: <code>` with a comment that says why.

## Dependency scans
Dependabot (`.github/dependabot.yml`) opens one grouped PR a month for Python package updates and one for GitHub Actions updates. Its vulnerability report is the repository's **Security** tab, under **Dependabot**. With security updates turned on in the repository settings, Dependabot also opens a PR for each alert right away, so it doesn't wait for the monthly run.

## Adding or updating packages
- Add a package: `uv add <package>`. For tools only needed in development or CI (like `coverage`), use `uv add --dev <package>`.
- Commit `pyproject.toml` and `uv.lock` together. Heroku's Python buildpack installs production dependencies from `uv.lock`; CI checks that the lock file matches `pyproject.toml`.
- Use `uv run` for project commands so they use the locked environment.

## AI code review
Codex (the `chatgpt-codex-connector` bot) reviews every pull request. It's set up in the team's [Codex settings](https://chatgpt.com/codex/cloud/settings/general), not in a workflow. It reviews when a PR is opened or marked ready, and when someone comments `@codex review`. It may also re-review after later pushes on its own. Findings show up as review comments tagged P0 (most severe) to P3. The review is advisory: a teammate still has to review and approve before merging, and every P0 and P1 finding needs a fix or a reply first. To change what Codex looks for, edit the *Review guidelines* section of [`AGENTS.md`](AGENTS.md#review-guidelines).

## Pull request labels and release notes
Automatic labels: `ci` for `.github/**`; `tests` for `tests.py`, any `tests/` folder, and `binge_and_bosses/features/**`; `documentation` for `**/*.md`.
Add `feature` by hand for new user-facing behavior, or `bug` for fixes.
Starting with `sprint2`, generate GitHub Release notes to group PRs as Features, Bug fixes, Tests, CI and tooling, Documentation, then Other changes.
A PR appears in the first matching category; add its manual label before generating the notes.

## Sprint Plan

| Sprint  | Deliverables |
|---|---|
| 1  | User accounts (with sign up & log-in), game search with third-party API integration, view games (database & Backlog CRUD), Basic UI navigation  |
| 2  | Add games, set status, rate & review games |
| 3  | Review games, friend connections, profile customization, review ratings from friends |
| 4  | AI Recommendations (AI API integration using backlog as context; one line recommendation), Friend activity |

## AI Usage Log

| Date       | AI        | Use  |
| --- | --- | --- |
| 09/28/2026 | Pardot AI | Used to refine sprint 0-2 on it's concluding stages to reformat logi UI diagrams and storyboards |
| 10/04/2026 | Pardot AI | Advice on Django secret key implementation and avoiding a push to render |
| 10/04/2026 | Pardot AI | Django app deployment instructions post settings.py modification |
| 10/05/2026 | Claude | Render deployment debugging |
| 10/06/2026 | Claude Code (Claude Opus 5.5) | Generated the landing page tests in `games/tests.py` (a saved game appears on the home page; the empty-list message appears when there are no games) and the README test instructions, and ran them locally. Submitted in a pull request for teammate review before merging. |
| 10/12/2026 | Claude Code (Claude Opus 5.5) | Wrote the AI code review workflow, its script and unit tests, and the reviewer guide in `.github/`. Laura reviewed the code and set the API key secret; submitted in a pull request for teammate review. |
| 10/12/2026 | Claude Code (Claude Opus 5.5) | Extended the AI review so it reads the PR's commit messages, its previous review, and teammates' comments, with tests. Laura reviewed it; submitted in a pull request for teammate review. |
| 10/12/2026 | Claude Code (Claude Opus 5.5) | Made the AI review handle huge diffs (per-file and per-directory limits, a list of all changed files) so a committed package can't hide the app's changes, with tests. Laura reviewed it; submitted in a pull request for teammate review. |
| 10/12/2026 | Claude Code (Claude Opus 5.5) | Edited the AI reviewer guide so the bot stops asking authors to confirm how outside APIs behave, and keeps unlikely edge cases out of Must fix. Laura reviewed it; submitted in a pull request for teammate review. |
| 10/12/2026 | Claude Code (Claude Opus 5.5) | Moved the project to uv: wrote `pyproject.toml`, generated `uv.lock` and the pinned `requirements.txt`, pinned Python 3.12, switched CI to uv with a check that `requirements.txt` matches the lock, and updated the README setup steps. Submitted in a pull request for teammate review. |
| 10/14/2026 | Claude Code (Claude Opus 5.5) | Drafted the team docs in `docs/` (project layout, pull requests, testing, deployment) from the current code and workflows. Opened as a draft pull request for Laura and the team to review. |
| 10/16/2026 | Claude Opus 5.5 | Generated log out button tests (log out button logs user out and removes their session from the database and index page displays correctly depending on if user is logged in) and library page tests(library page redirects logged out users to login and library displays correctly for logged in users) in `games/tests.py`. Also created placeholder library html template. |
| 10/18/2026 | Claude Sonnet 5.5 | Help assisting in created HTML for the login and signup views. |
| 10/18/2026 | Codex (GPT-6 Astra) | Help with the rawg.io api implementation as the documentation was not useful, help with the process of calling the API and generated barebones HTML views to test the function out. Also used to help learn how test API functionality with patch and mock, so we can simulate calling the API. Also used it for refrence on how to make these API tests |
| 10/19/2026 | Claude Code (Claude Opus 5.5) | Compared the project with the Sprint 1 goals. Changed the login error to "Invalid username or password." so it's the same for a wrong password and an unknown username (story #8), with a test written first and seen failing. Laura reviewed it; submitted in a pull request for teammate review. |
| 10/19/2026 | Claude Code (Claude Opus 5.5) | Brought the team docs up to date with `main` (shared base template, login forms, library page, a table of the site's URLs, Behave status) and resolved the merge conflict in this log. Checked the course's sprint requirements first: the AI usage log must stay in this README. Laura reviewed it; submitted in a pull request for teammate review. |
| 10/19/2026 | Claude Code (Claude Opus 5.5) | Designed the Behave setup with Laura (`docs/design/behave.md`), tried behave-django on our Django version first, then wrote the feature files for stories #7 and #8 (watched them fail before writing the steps), the step code, the CI step and the README instructions. Laura reviewed it; submitted in a pull request for teammate review. |
| 10/22/2026 | OpenAI Codex | Prepared the Sprint 1 report and release notes from repository code, CI logs and browser checks; reconciled completed issues and GitHub Projects cards; created the sprint1 release. No application code was changed. Laura will review the submission documents before submitting them to Canvas. |
| 11/02/2026 | Codex (GPT-6.1 Sol), Claude Code (Claude Opus 5.5) | Generated the game details failure redirect, search query links and messages, the session fallback that keeps search results during a RAWG outage, placeholder cover, unit tests, and Behave scenarios and steps for stories #9 and #10, using one shared `@fake_rawg` hook in `features/environment.py` with the library scenarios. Submitted in a pull request for teammate review. |
| 11/02/2026 | Codex (GPT-6.1 Sol), Claude Code (Claude Opus 5.5) | Generated the PR path-label rules, labeler workflow, grouped release notes configuration, and README label instructions; validated the globs against merged PRs and ran configuration and Django checks. Submitted in a pull request for teammate review. |
| 10/30/2026 | Claude Opus 5.5 | Created catalog.py, the add_to_library view and modified details.html to add a add to library button. Code was reviewd by Carlos |
| 11/01/2026 | Google Gemini 4 Argon  | Created tests for catalog.py and for the add_to_library view. Test reviewed to cover good and bad paths and mutations were added to verify test were correctly catching bugs |
| 11/02/2026 | Google Gemini 4 Argon  | Created and extended tests for the remove from library view and the library page. Test reviewed by Carlos |
| 11/02/2026 | Claude Opus 5.5 | Created view for remove_from_library, assisted with modification of library page and created the behave step code and environment.py file for the add to library feature|
| 11/02/2026 | Codex (GPT-6.1 Sol), Claude Code (Claude Opus 5.5) | Merged main into the team docs branch, kept both sides' AI usage log rows, and updated the project layout, PR, testing and deployment pages for Behave, RAWG and current account behavior. Checked the documented commands and kept unconfirmed Render settings marked. Submitted in a pull request for teammate review. |
| 11/02/2026 | Codex (GPT-6.1 Sol), Claude Code (Claude Opus 5.5) | Generated the PR template and proposed team conventions in `AGENTS.md` for #31, checked the documented commands and relative links, and kept new conventions marked for team discussion. Submitted in a pull request for teammate review. |
| 11/02/2026 | Codex (GPT-6.1 Sol), Claude Code (Claude Opus 5.5) | Generated the generic sign-up error for a taken email or username and regression tests, and enabled story #7's duplicate-email Behave scenario. Submitted in a pull request for teammate review. |
| 11/03/2026 | Claude Code (Claude Opus 5.5), Codex (GPT-6.1 Sol) | Upgraded certifi to fix Dependabot alert #1 (compromised emSign root certificates) with `uv lock --upgrade-package certifi`, regenerated `requirements.txt`, and ran the CI steps locally. Submitted in a pull request for teammate review. |
| 11/03/2026 | Codex GPT 6.1 Sol | Troubleshooting automatic deployment to the Render website; wrote the .yaml job that checks for successful CI checks |
| 11/03/2026 | Codex (GPT-6.1 Sol), Claude Code (Claude Opus 5.5) | Generated ratings and reviews on library entries for stories #13 and #14, the form and game-page display, unit tests and Behave scenarios written first with fake RAWG answers, and updated the project and testing docs. Submitted in a pull request for teammate review. |
| 11/03/2026 | Claude Code (Claude Opus 5.5), OpenAI Codex | Helped prepare the Sprint 2 release notes and submission materials for the `sprint2` release. No application code was changed. Laura reviewed them before submitting to Canvas. |
| 11/05/2026 | Claude Code (Claude Opus 5.5) | Cleaned up Sprint 2 issues, milestones and project board cards after the release, and removed the "Proposed:" markers from `AGENTS.md` and the PR template after the team agreed on them (#31). Submitted in a pull request for teammate review. |
| 11/12/2026 | Claude Sonnet 5.5 | Creating test cases, creating CSS and HTML |
| 11/12/2026 |Claude Opus 5.5| Helped identify and change tests and models that needed to change with game detail's view using catalog.py get_or_import|
| 11/15/2026 | Claude Sonnet 5.5 | Help creating change avatar architecture, general troubleshooting, and creating tests along with CSS and HTML |
| 11/15/2026 | Claude Code (Claude Opus 5.5) | Built the landing page (#79) and the player home page: the example library, the four how-it-works steps, dark mode and the logo, library stats, games popular with other players and recently added games. Wrote the unit tests and Behave scenarios first, and checked the pages at phone and desktop width in light and dark mode. Submitted in a pull request for teammate review. |
| 11/15/2026 | Claude Code (Claude Opus 5.5) | Redesigned the Library page (cover grid, status and rating on each card, sort by recent, title or rating) and the Search page (result cards with cover and year, and an In library marker) to match the landing page. Wrote the unit tests first. Submitted in a pull request for teammate review. |
| 11/15/2026 | Claude Code (Claude Opus 5.5) | Replaced RAWG with IGDB: a client that caches the Twitch token and retries once with a new one, search ranking that leaves out mods and alternate editions, cover images, the `rawg_id` to `igdb_id` migration, and updated tests, Behave fakes, CI settings and docs. Kept the database caching from #81. Wrote the client tests first with fake responses. Submitted in a pull request for teammate review. |
| 11/15/2026 | OpenAI Codex (GPT-6 Luna) | Updated the CI deploy job for direct Heroku Git deployment after CI, added Heroku web and release commands, removed obsolete Render build configuration, and updated deployment docs. Ran the existing CI and local production-command checks. No application behavior changed. |
| 11/15/2026 | Claude Code (Claude Opus 5.5) | Redesigned the game page around the player's save file: cover and facts, IGDB and player scores, a star picker, a review box with a live character count, removal with a confirmation, and every player's review. The status picker is display-only until story #12 connects it. Wrote the unit tests first. Submitted in a pull request for teammate review. |
| 11/15/2026 | Claude Opus 5.5| Fixed and adjusted code that was connected to or need to account for the changes to the Catalog model for Story #12. Also assisted in this features branch managment and rebasing. |
| 11/15/2026 | Gemini 4 Carbon| Created the unit tests for the play status feature and the behave feature file and steps.|
| 11/16/2026 | OpenAI Codex | Implemented Story 10 friend requests (#15): relationship constraints, permission-checked actions, Friends page, unit tests and five Behave scenarios. Started with failing tests before implementation. Friend activity remains separate (#18). |
| 11/17/2026 | OpenAI Codex | Added a local Redis Compose service, environment-based Django cache connection, cache reuse tests and setup instructions. Isolated IGDB unit-test caches and updated the token-refresh test to bypass cached search results. |
| 11/17/2026 | OpenAI Codex | Added required production REDIS_URL configuration, explicit TLS certificate verification settings for Heroku KVS, isolated configuration regression tests written and seen failing first, and production setup/smoke-check instructions. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Found the open Dependabot finding (soupsieve 3.0.3, GHSA-mmhr-3c5m-f64f) with pip-audit, upgraded soupsieve to 4.1.1 in `uv.lock`, and ran the unit tests, Behave and coverage. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Wrote the production smoke test for #35 (`.github/scripts/smoke-test-production.sh`), the deploy job step that runs it, and the deployment docs. Ran it against the live site, plus a commit that was never deployed and a bad URL to check that it fails. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Set up Ruff with its PyLint and Flake8 rules (#36) and Dependabot updates (#38). Fixed the 68 existing findings, added the `lint` CI job with its report, and documented both. Ran the unit tests, Behave and coverage locally. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Checked that bingeandbosses.com and www serve the app over HTTPS (#39), pointed the README, deployment docs and deploy job at it, and made Heroku redirect HTTP to HTTPS with secure cookies. Wrote the settings tests first and saw them fail. Ran the unit tests, Behave and coverage locally. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Removed the two whitespace-only lines that failed `lint` on `main` after #90, and restored the 11/15 Gemini and 11/16 Codex log rows that #90's merge mixed together. Ran `ruff check`. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Diagnosed the 500 errors on production after the Cloudinary config vars were set (releases v25 to v27), changed the Cloudinary settings so static files and `collectstatic` keep working, and wrote two settings tests first and saw them fail. Ran the unit tests, Behave, coverage and Ruff locally. Submitted in a pull request for teammate review. |
| 12/1/2026 | Claude Sonnet 5.5 | Planned architecture for email based password reset, created templates, helped writing test cases |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Made search, game details and the Twitch token skip the cache and call IGDB when Redis is down (#99), with a logged warning, and updated the deployment docs. Wrote the three Redis-down tests first and saw them fail. Ran the unit tests locally. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Cached game IDs that IGDB doesn't know for the same hour as found games (#101), without caching IGDB failures. Wrote the tests first and saw the unknown-ID test fail. Ran the unit tests locally. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Pointed the README's Docker step at Docker's install page for every platform, with Docker Engine and the Compose plugin for Linux (#102). Checked that the links load. Submitted in a pull request for teammate review. |
| 12/01/2026 | Claude Code (Claude Opus 5.5) | Found why PR #119's `test` check failed (its SMTP settings need `EMAIL_HOST` when `DEBUG=False`), then changed CI's no-dev startup check to run with `DEBUG=False` and `collectstatic --dry-run` like Heroku's build. Checked that the step passes on `main` and fails on #119's settings. Submitted in a pull request for teammate review. |
| 12/01/2026 | Claude Code (Claude Opus 5.5) | Added an automatic Heroku rollback to the deploy job: it saves the live release before the push, rolls back to it if the smoke test fails, and smoke-tests the rolled-back release. Wrote `.github/scripts/production-release.sh` and the deployment docs. Added unit tests that run the script against a fake Heroku API (rollback, nothing to roll back, API down, no current release) and a CI step for the `.github/scripts` tests, and checked that the tests catch three deliberate bugs. Ran a read-only lookup on the real app, actionlint and ShellCheck. Submitted in a pull request for teammate review. |
| 12/05/2026 | Claude Code (Claude Opus 5.5) | Wrote the Behave scenarios and steps for password reset (#123): the full reset from the emailed link, an unregistered email, and used and expired links. Made scenarios send reset emails right away. Ran the scenarios before writing the steps and saw them fail. Ran the unit tests, Behave, coverage and Ruff locally. Submitted in a pull request for teammate review. |
| 12/01/2026 | Claude Code (Claude Opus 5.5) | Updated the docs, PR template and `AGENTS.md` for the Codex review bot: added a Review guidelines section to `AGENTS.md` (carried over from the old reviewer guide) and the rule that P0 and P1 findings are fixed or answered before approving. Removed the disabled OpenAI review workflow, its script, tests and guide. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Made the IGDB search cache key a hash of the trimmed, lowercased search text (#100), so searches that differ only in case share one entry and no search causes a `CacheKeyWarning`. Wrote the tests first and saw them fail. Ran the unit tests locally. Submitted in a pull request for teammate review. |
| 11/19/2026 | Claude Code (Claude Opus 5.5) | Added pagination to the Search page: every IGDB match (up to 500), 10 per page by default, a Show menu for 25, 50 or 100, Previous and Next buttons that stay in place, and a box to type a page number. Wrote the unit tests and Behave scenarios first. Submitted in a pull request for teammate review. |
| 12/5/2026 | Claude Code (Claude Opus 5.5) | Fixed the Codex review finding on #112: a game opened from a later search page now links “Back to results” to that same page and page size, and a details error returns there too. Wrote the unit tests first and saw them fail, then updated the Behave step to match. Ran the unit tests, Behave and Ruff locally. Pushed to the pull request for teammate review. |
| 12/6/2026 | Claude Code (Claude Opus 5.5) | Fixed a second Codex review finding on #112: a page size like `per_page=²` (which `isdigit()` accepts but `int()` rejects) gave a server error, and now falls back to 10 per page. Added the case to the fallback test first and saw it fail. Ran the unit tests, Behave and Ruff locally. Pushed to the pull request for teammate review. |
| 11/19/2026 | Claude Code (Claude Opus 5.5) | Redesigned the Search page result cards: uncropped box art, a release-type badge (main game, remake, remaster, port), the year, the IGDB score, a 3-line summary, genres and platform tags. Wrote the unit tests and Behave scenario first. Submitted in a pull request for teammate review. |
| 11/19/2026 | Claude Code (Claude Opus 5.5) | Researched where AI fits in the project (Jev, recommendations and search), then built search by description: an OpenAI model (`gpt-6-luna`) turns a description into IGDB genres, themes, game modes, platforms, years and a game to compare with, and IGDB finds the games. Wrote the tests first and saw them fail. Ran the unit tests, Behave, coverage and Ruff locally, and checked six descriptions against the real OpenAI and IGDB APIs with a separate dev Twitch app. |
| 12/05/2026 | Claude Code (Claude Opus 5.5) | Fixed a Codex review finding on #110: search by description now ignores release years that can't become dates (a typo like 20200), so it no longer fails with a server error. Added a test for it. Ran the unit tests, Behave and Ruff locally. |
| 11/19/2026 | Claude Code (Claude Opus 5.5) | Added a loading animation to search by description (status steps, a sweeping bar and placeholder cards), since the model takes a few seconds. After Laura found bad results ("third person moba", "hades but shorter", "zelda but darker"), switched search by description from IGDB genre and platform filters to model-suggested games that IGDB confirms by title. Wrote the tests first and saw them fail. Ran the unit tests, Behave and Ruff locally, and checked ten descriptions against the real OpenAI and IGDB APIs. Then moved the search box into one top bar for visitors and players (Library and Friends links, an AI mode switch, a menu that offers a title search or an AI search for the same text, and an account menu), and added Titles and AI picks tabs on the results page. Checked it in a browser at desktop and phone widths, in light and dark mode. |
| 12/06/2026 | Claude Code (Claude Opus 5.5) | Fixed a Codex review finding on #116: a game opened from AI picks now keeps AI mode on in the top bar, so pressing Enter repeats the description search instead of running a title search. Merging #112 had dropped the mode from the game page. Wrote a test first and saw it fail. Ran the unit tests, Behave and Ruff locally. |
| 11/19/2026 | Claude Code (Claude Opus 5.5) | Redesigned the landing page's step demos: a status menu in place of the 5 status pills, a Find it demo that matches the new search box and result cards, and health bars on the step labels. Updated the two landing tests for the new markup, ran the unit tests, Behave and Ruff, and checked the page in dark mode, light mode and at phone width. Submitted in a pull request for teammate review. |
| 11/17/2026 | Claude Code (Claude Opus 5.5) | Ran `ruff format` once over the codebase (#36) as a formatting-only commit, listed it in `.git-blame-ignore-revs`, and added a `ruff format --check` step to the `lint` CI job. Ran the unit tests, Behave and coverage locally. Submitted in a pull request for teammate review. |
| 12/07/2026 | Claude Code (Claude Opus 5.5) | Fixed security report finding F3 (anonymous requests drive unlimited IGDB calls). Added per-visitor limits on searches, searches by description, and game pages, stopped saving a `Game` row when someone only opens a game page, stopped saving visitors' searches in the session, and cut searches to the search box's 300 characters. Wrote the tests first and saw them fail. Ran the unit tests, Behave, coverage and Ruff locally. Submitted in a pull request for teammate review. |
| 12/07/2026 | OpenAI Codex | Helped implement Story 11 friend activity (#18): corrected the activity query placement, added the Friends page activity section, and wrote unit tests and Behave scenarios. |
| 12/08/2026 | Codex (GPT-6.2 Sol), Claude Code (Claude Opus 5.5) | Claude Code scoped the platform details story (#111). Codex linked platform tags on search and recommendation cards to IGDB platform pages, made long lists expandable, and added platform versions, hardware facts, official websites, and popular games. Codex wrote unit tests and Behave scenarios and checked the pages on desktop and mobile with fake IGDB responses. Submitted in a pull request for teammate review. |
| 12/08/2026 | Codex (GPT-6.2 Sol), Claude Code (Claude Opus 5.5) | Claude Code planned the work for #137. Codex wrote the failing unit tests and Behave scenarios, added the Cancel button and seven-day cooldown after a decline, updated the project layout docs, and ran the full test suite. Submitted in a pull request for teammate review. |
| 12/07/2026 | Claude Opus 5.5 | Assisted in enabling HSTS and added a CSP that has both a reporting mode and an eforcing mode that can be toggled between. Also created test to verify behavior of both modes of the CSP. Also helped update the deployment doc to reflect changes.|
| 12/08/2026 | Claude Code (Claude Opus 5.5) | For the security report's F4 (#131): wrote failing tests first, then declared the username and email fields on our own `User` model (ASCII usernames, reserved names, a case-insensitive email constraint), and added per-IP limits to signup and friend requests. Checked production for data the new constraint would reject (none). Submitted in a pull request for teammate review. |
| 12/08/2026 | Claude Code (Claude Opus 5.5) | For the security report's hardening items (#135): wrote a failing test, then added middleware so signed-in pages send `Cache-Control: no-store`. Also added a read-only `permissions:` block to CI, pinned actions by commit SHA and removed the unused `djangorestframework`. Submitted in a pull request for teammate review. |
| 12/08/2026 | Codex (GPT-6.2 Sol), Claude Code (Claude Opus 5.5) | Planned Story 2 and built the Recommendations page, the OpenAI prompt, and the IGDB checks. Reused the search cards and loading panel, added a short reason to each pick, and added Load more in groups of ten. Ran Django and Behave before and after implementation, then checked coverage and Ruff. Submitted in a pull request for teammate review. |
| 12/08/2026 | Codex (GPT-6.2 Sol), Claude Code (Claude Opus 5.5) | Claude Code planned player blocking (#139). Codex wrote the unit tests and Behave scenarios first, saw them fail, then added the Block and Unblock actions, migration, and Friends page controls. Codex ran the unit tests, Behave, coverage, and Ruff. Submitted in a pull request for teammate review. |
| 12/08/2026 | Claude Code (Claude Opus 5.5) | Prepared the Sprint 4 report, release notes and submission checklist from the repository, CI logs, the Heroku release and the board; checked the marketing video's length and visibility; added the video link to this README; fixed the broken AI usage log table and brought the README and `docs/` up to date with `main`. No application code was changed. Laura reviews the submission documents before submitting them to Canvas. |
