# Team conventions

The team agreed on this guide and the PR template on Discord (#31).
Rules below come from the linked team docs and that agreement.

## Build/setup and tests

For local app setup, read the [README](README.md#how-to-run-binge--bosses).
For production deployment, read [Deployment](docs/deployment.md).
Run the following from the repository root; after `cd`, all tests run from
`binge_and_bosses/`. These are test-only values; leave `DATABASE_URL` unset
and keep production credentials out of local `.env` files used for tests.
See [Testing](docs/testing.md) for test behavior, coverage and skipped `@wip` scenarios.

```bash
export SECRET_KEY=ci-only-not-a-real-key DEBUG=True IGDB_CLIENT_ID=test-id IGDB_CLIENT_SECRET=test-secret
unset DATABASE_URL
uv sync --locked
cd binge_and_bosses
uv run --locked python manage.py test
uv run --locked python manage.py behave --simple
uv run --locked coverage run manage.py test
uv run --locked coverage run --append manage.py behave --simple
uv run --locked coverage report -m --fail-under=80
cd .. && uv run --locked ruff check . && uv run --locked ruff format --check .
```

## Code conventions

Read [Project layout](docs/project-layout.md) before placing code or changing URLs, templates or users.

- Put Django code in `binge_and_bosses/`: accounts in `authentication/`, settings pages in `profiles/`, friends in `friends/`, games in `games/`.
- Use `settings.AUTH_USER_MODEL` in model fields and `get_user_model()` in code.
- Use fake IGDB responses in tests; never call the real API.
- New pages extend `base.html` (the shared `templates/base.html`) and fill its blocks.
- Commit migrations with model changes; never delete or edit existing migrations by hand.
- Keep secrets, `.env`, databases, virtual environments and generated static files out of commits.

## Pull requests and definition of done

Read [Pull requests](docs/pull-requests.md) before opening, reviewing or merging a PR.
Aim for under ~400 changed lines per PR; split unrelated work.
Use merge commits when merging PRs.

- Link the story or issue with `Closes #<number>` and explain what changed and why.
- For each feature, include the story's Gherkin as a Behave `.feature` file in the same PR
  ([agreed design, decision 9](docs/design/behave.md#decisions)).
- Write tests first and see them fail before implementing the behavior; record commands and results.
- CI's `lint` check passes with no Ruff findings and no unformatted files.
- CI's `test` check passes, including unit tests, Behave and at least 80% combined coverage.
- Before approving, CI is green and every Codex P0 or P1 finding is fixed or answered
  (see [Review guidelines](#review-guidelines)).
- When AI helps, describe the tool and its work in the PR and add a matching
  [README AI usage log](README.md#ai-usage-log) row.
- Get one teammate approval after the last push; another push needs approval again.

## Review guidelines

Codex reviews each PR (see [Pull requests](docs/pull-requests.md#what-runs-on-your-pr)).
Teammates treat P0 and P1 findings as blocking, so a false P1 costs them more than a missed edge case.

- Rate a finding P1 only when it's likely in normal use of this five-person class project over the
  next few months: a bug on ordinary input, a security hole, broken tests or deployment, or new
  behavior with no test. Edge cases that need unusual input go under P2, with what it takes to trigger them.
- Check Django security: `DEBUG` and `ALLOWED_HOSTS`, login and ownership checks on views, CSRF on
  forms, raw SQL built from user input, and user content marked `|safe` or `mark_safe`.
- Name the specific behavior a test is missing, or the break a test would still pass through.
- Flag committed dependencies or generated files as P1: a copied package, a virtual environment,
  `site-packages`, a database, `staticfiles/` or `.env`. Packages belong in `pyproject.toml` and `uv.lock` via `uv add`.
- Suggest a split when a PR mixes unrelated work or changes more than ~400 lines.
- Leave formatting and naming to Ruff.
- State a misuse of Django, Heroku or another outside service as a finding with its reason.
