#!/usr/bin/env bash
# Publish a build folder (decks, reports, review samples) to a "builds" branch so Claude can fetch
# it with git for review. The branch is force-pushed as a single commit each time, so old builds do
# not pile up. main never contains built decks.
#
# The main repo is public, and built decks are paid content, so builds never go to this repo's own
# branch while it is public. They go to the private repo named by the BUILDS_REPO variable (e.g.
# efrrun/cloze-enough-builds), pushed with the BUILDS_TOKEN secret. Without both, nothing is published.
set -euo pipefail
src="$1"; msg="$2"
[ -d "$src" ] || { echo "no $src folder, skipping"; exit 0; }
if [ "${REPO_PRIVATE:-false}" = "true" ] && [ -z "${BUILDS_REPO:-}" ]; then
  remote="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
elif [ -n "${BUILDS_REPO:-}" ] && [ -n "${BUILDS_TOKEN:-}" ]; then
  [ "$BUILDS_REPO" != "$GITHUB_REPOSITORY" ] || { echo "::error::BUILDS_REPO must be a separate private repo"; exit 1; }
  remote="https://x-access-token:${BUILDS_TOKEN}@github.com/${BUILDS_REPO}.git"
else
  echo "::warning::Not publishing $src: this repo is public. Set the BUILDS_REPO variable and BUILDS_TOKEN secret to publish builds to a private repo."
  exit 0
fi
publish() {
  tmp=$(mktemp -d)
  cp -r "$src" "$tmp/"
  cd "$tmp" || return 1
  git init -q -b builds
  git config user.name "cloze-enough-bot"
  git config user.email "actions@users.noreply.github.com"
  # keep the other build folder (out / out_noaudio) from the previous publish, and inside each folder keep
  # the languages this run did not build (so a "spa fra deu" run does not wipe the "yue tgl vie" decks)
  if git fetch -q --depth 1 "$remote" builds 2>/dev/null; then
    for d in out out_noaudio; do
      if [ ! -e "$d" ]; then
        git checkout -q FETCH_HEAD -- "$d" 2>/dev/null || true
      else
        for sub in $(git ls-tree --name-only FETCH_HEAD "$d/" 2>/dev/null); do
          [ -e "$sub" ] || git checkout -q FETCH_HEAD -- "$sub" 2>/dev/null || true
        done
      fi
    done
  fi
  git add -A
  git commit -q -m "Build: $msg"
  # lease on the commit we merged with, so a build published meanwhile by another run is never lost
  base=$(git rev-parse -q --verify FETCH_HEAD 2>/dev/null || true)
  git push -q --force-with-lease="builds:${base}" "$remote" builds
}
# two runs finishing together race for the branch: retry with a fresh merge
for attempt in 1 2 3 4 5; do
  (publish) && break
  [ "$attempt" = 5 ] && exit 1
  echo "push failed, retrying ($attempt)"; sleep $((attempt * 15))
done
echo "published $src to the builds branch"
