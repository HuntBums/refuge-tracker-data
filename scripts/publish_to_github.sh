#!/usr/bin/env bash
# One-time setup: creates a public GitHub repository for the tracker's data and
# scheduled job, pushes this folder, and prints the public data URL to put in deploy.json.
# Needs the GitHub CLI signed in to the account that should own the repository.
set -euo pipefail
REPO="${1:-refuge-tracker-data}"
OWNER="$(gh api user --jq .login)"
cd "$(dirname "$0")/.."
[ -d .git ] || git init -q -b main
git add -A
git -c user.name="refuge-tracker-bot" -c user.email="refuge-tracker-bot@users.noreply.github.com" commit -qm "Refuge tracker: initial data and scheduled job" || true
gh repo create "$OWNER/$REPO" --public --source . --push --description "CDFW California refuge waterfowl hunt results, checked automatically. Powers the Hunt Bums refuge tracker."
gh workflow enable "Refuge tracker update" -R "$OWNER/$REPO" || true
gh workflow run "Refuge tracker update" -R "$OWNER/$REPO"
URL="https://raw.githubusercontent.com/$OWNER/$REPO/main/data/dataset/public.json"
printf '{"public_data_url": "%s"}\n' "$URL" > deploy.json
echo "Public data URL: $URL"
