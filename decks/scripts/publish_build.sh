#!/usr/bin/env bash
# Publish a build folder (decks, reports, review samples) to Ethan's Google Drive, in
# "Cloze Enough/Deck builds/<out or out_noaudio>/<code>/", so Claude can read it with the Drive
# connector. The GitHub repo is public and built decks are paid content, so builds never go to git
# or to Actions artifacts.
#
# Files are POSTed to the Apps Script web app in drive_upload.gs. Needs the DRIVE_UPLOAD_URL and
# DRIVE_UPLOAD_KEY secrets; without both, nothing is published. Each language folder is replaced as a
# whole; languages this run did not build are left alone. Loose media/ folders are skipped because
# the audio is already inside each .apkg.
set -euo pipefail
src="$1"; msg="$2"
[ -d "$src" ] || { echo "no $src folder, skipping"; exit 0; }
if [ -z "${DRIVE_UPLOAD_URL:-}" ] || [ -z "${DRIVE_UPLOAD_KEY:-}" ]; then
  echo "::warning::Not publishing $src: set the DRIVE_UPLOAD_URL and DRIVE_UPLOAD_KEY secrets."
  exit 0
fi
top=$(basename "$src")
tmp=$(mktemp)
enc() { python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"; }
call() {  # call <query> [file]: POST to the web app, retrying, and require the answer "ok"
  local q="$1" body="${2:-/dev/null}" out
  for attempt in 1 2 3 4 5; do
    # -L follows Apps Script's redirect (as a GET, which is what it expects)
    out=$(curl -sS -L --max-time 600 -H 'Content-Type: text/plain' --data-binary "@$body" \
          "$DRIVE_UPLOAD_URL?key=$(enc "$DRIVE_UPLOAD_KEY")&$q" 2>&1) && [ "$out" = "ok" ] && return 0
    # Google answers with an HTML page when the web app is missing, not public or failed: show its title
    title=$(printf '%s' "$out" | grep -o '<title>[^<]*</title>' | head -1 || true)
    err=$(printf '%s' "$out" | sed -n 's/.*<div[^>]*>\(Exception[^<]*\|Script function[^<]*\|[^<]*[Ee]rror[^<]*\)<.*/\1/p' | head -1 || true)
    echo "upload attempt $attempt failed: ${title:-${out:0:200}} ${err}"; sleep $((attempt * 10))
  done
  return 1
}
upload() {  # upload <file> <drive folder path>
  base64 -w0 "$1" > "$tmp"
  call "path=$(enc "$2")&name=$(enc "$(basename "$1")")" "$tmp"
}
echo "Build: $msg ($(date -u +%Y-%m-%dT%H:%MZ))" > "$src/BUILD.txt"
for d in "$src"/*/; do
  [ -d "$d" ] || continue
  code=$(basename "$d")
  call "action=clear&path=$(enc "$top/$code")"
  find "$d" -type f -not -path '*/media/*' -print0 | while IFS= read -r -d '' f; do
    rel=$(dirname "${f#"$d"}"); sub="$top/$code"; [ "$rel" != "." ] && sub="$sub/$rel"
    upload "$f" "$sub"
  done
done
for f in "$src"/*; do [ -f "$f" ] && upload "$f" "$top"; done
rm -f "$tmp"
echo "published $src to Google Drive (Deck builds/$top)"
