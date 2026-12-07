# Pull requests

Nobody can push to `main` directly. Every change goes through a pull request (PR).

## The usual flow
1. **Claim the issue.** Assign yourself and move it to *In Progress* on the [Sprint Board](https://github.com/orgs/CS4300-CS5300-FA26/projects/5), so nobody else starts the same thing.
2. **Branch from the latest `main`:**
   ```bash
   git switch main
   git pull
   git switch -c short-description-of-change
   ```
3. **Commit and push.** Commit messages say what changed ("Add search results page"), not "updates" or "fix".
4. **Open the PR.** Put `Closes #<issue number>` in the description so the issue closes when the PR merges. Move the issue to *In Review*.
5. **Wait for checks and a review** (below).
6. **Merge** once it's approved and the checks are green. Delete the branch afterward.

Not ready for review yet? Open it as a **draft**. Teammates can see it and comment, and Codex waits until you mark it ready.

## What runs on your PR
| Check | What it does | If it fails |
| --- | --- | --- |
| **CI** (`ci.yaml`) | Installs the locked packages, runs unit tests then Behave, requires 80% combined coverage, and checks that Django starts like production (no dev packages, `DEBUG=False`). Also runs on every push to any branch. | Click *Details* and read the log. Tests or coverage: see [Testing](testing.md). Lock errors: see the README's *Adding or updating packages*. |
| **Lint** (`lint` job in `ci.yaml`) | Runs `ruff check` with the PyLint and Flake8 rules in `pyproject.toml`, then `ruff format --check`. Findings show on the changed lines; the full report is in the job summary and the `ruff-report` artifact. | Run `uv run ruff check .` locally and fix each finding. For formatting, run `uv run ruff format .`. See the README's *Linting*. |
| **Codex review** (`chatgpt-codex-connector` bot) | Reviews the PR when it's opened or marked ready, and when someone comments `@codex review`. It may also re-review after later pushes on its own. Findings show on the changed lines, tagged P0 (most severe) to P3. If it finds nothing, it reacts with 👍. | It never blocks merging, but fix or answer every P0 and P1 finding before approving. Treat it as one reviewer's opinion: fix what's right, reply on what's wrong. What it looks for is in the *Review guidelines* section of [`AGENTS.md`](../AGENTS.md#review-guidelines). |

## Getting it merged
- **CI's `test` check must pass.** A PR with failing tests or coverage below 80% can't merge, even if it's approved. The Codex review isn't a required check.
- Behave skips scenarios tagged `@wip`. That keeps unfinished criteria visible without failing CI; see [Testing](testing.md#behave-scenarios).
- **One approval from a teammate** is required.
- **The last push needs approval.** If you push after someone approved, a teammate must approve again.

## Reviewing a teammate's PR
- Pull the branch and run it if the change is visible in the browser.
- Check that tests cover the new behavior, not just that CI is green.
- Ask questions. "Why X?" is a fine review comment.
- Approve when you'd be comfortable fixing a bug in this code yourself.

## Commit attribution
The course only credits commits linked to your GitHub account. Check yours once:

```bash
git config user.email
```

That email must be one listed in your GitHub account's email settings. If a commit shows someone else's avatar or no avatar on GitHub, ask in Discord before pushing more.

## Things to avoid
- **PRs that depend on another open PR** ("stacked" PRs). They're hard to review and merge in the right order. Branch from `main` and wait if you need someone else's work.
- **Huge PRs.** Smaller PRs get reviewed faster and better. Split by feature if you can.
- **Committing `db.sqlite3`, `.env`, `.venv/`, or `staticfiles/`.** They're in `.gitignore`. If `git status` shows one, don't `git add` it.
- **`pip install` into the project.** Use `uv add` so `pyproject.toml` and `uv.lock` stay in step (see the README).
