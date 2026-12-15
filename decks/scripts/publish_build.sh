#!/usr/bin/env bash
# Publish a build folder (decks, reports, review samples) to the separate "builds" branch so Claude
# can fetch it with git for review. The branch is force-pushed as a single commit each time, so old
# builds do not pile up. main never contains built decks.
set -euo pipefail
src="$1"; msg="$2"
[ -d "$src" ] || { echo "no $src folder, skipping"; exit 0; }
remote="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
tmp=$(mktemp -d)
cp -r "$src" "$tmp/"
cd "$tmp"
git init -q -b builds
git config user.name "cloze-enough-bot"
git config user.email "actions@users.noreply.github.com"
# keep the other build folder (out / out_noaudio) from the previous publish
if git fetch -q --depth 1 "$remote" builds 2>/dev/null; then
  for d in out out_noaudio; do
    [ -e "$d" ] || git checkout -q FETCH_HEAD -- "$d" 2>/dev/null || true
  done
fi
git add -A
git commit -q -m "Build: $msg"
git push -q -f "$remote" builds
echo "published $src to the builds branch"
