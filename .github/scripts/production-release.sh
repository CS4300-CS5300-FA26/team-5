#!/usr/bin/env bash
# Finds and restores Heroku releases for the CI deploy job.
#
#   production-release.sh live
#       Writes the live release as step outputs: release_id, version and
#       commit (the deployed Git commit).
#   production-release.sh rollback RELEASE_ID
#       Rolls the app back to RELEASE_ID, unless it's already live.
#       Writes rolled_back=true or rolled_back=false as a step output.
#
# A Heroku rollback restores that release's code and config vars. It doesn't
# undo database migrations.
#
# Needs: HEROKU_API_KEY, HEROKU_APP. Outputs go to GITHUB_OUTPUT, or to stdout
# when it isn't set (for local runs).
set -euo pipefail

: "${HEROKU_API_KEY:?}" "${HEROKU_APP:?}"
outputs="${GITHUB_OUTPUT:-/dev/stdout}"

heroku_api() {
  curl -sS --fail --max-time 30 \
    -H "Accept: application/vnd.heroku+json; version=3" \
    -H "Authorization: Bearer ${HEROKU_API_KEY}" \
    "$@"
}

# Prints "ID VERSION SLUG_ID" for the release Heroku is serving now.
# Failed releases never become current, so this skips them.
live_release() {
  heroku_api -H "Range: version ..; order=desc, max=20" \
    "https://api.heroku.com/apps/${HEROKU_APP}/releases" | python3 -c 'import json, sys
for release in json.load(sys.stdin):
    if release["current"]:
        slug = release.get("slug") or {}
        print(release["id"], release["version"], slug.get("id") or "")
        break
else:
    sys.exit("No current release found in the latest 20 releases.")'
}

case "${1:-}" in
  live)
    live="$(live_release)"
    read -r id version slug_id <<<"$live"
    commit=""
    if [ -n "$slug_id" ]; then
      commit="$(heroku_api "https://api.heroku.com/apps/${HEROKU_APP}/slugs/${slug_id}" \
        | python3 -c 'import json, sys; print(json.load(sys.stdin)["commit"] or "")')"
    fi
    echo "Live release: v${version} (commit ${commit:-unknown})."
    printf 'release_id=%s\nversion=%s\ncommit=%s\n' "$id" "$version" "$commit" >>"$outputs"
    ;;
  rollback)
    target="${2:?Give the release ID to roll back to.}"
    live="$(live_release)"
    read -r id version _ <<<"$live"
    if [ "$id" = "$target" ]; then
      echo "::notice::The release from before this deploy (v${version}) is still live, so there's nothing to roll back."
      echo "rolled_back=false" >>"$outputs"
      exit 0
    fi
    rollback="$(heroku_api -X POST -H "Content-Type: application/json" \
      -d "{\"release\": \"${target}\"}" \
      "https://api.heroku.com/apps/${HEROKU_APP}/releases" \
      | python3 -c 'import json, sys; r = json.load(sys.stdin); print("v%s (%s)" % (r["version"], r["description"]))')"
    echo "::warning::Rolled ${HEROKU_APP} back from v${version}: ${rollback}. Database migrations from the failed deploy were not undone."
    echo "rolled_back=true" >>"$outputs"
    ;;
  *)
    echo "Usage: $0 live | rollback RELEASE_ID" >&2
    exit 2
    ;;
esac
