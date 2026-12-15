#!/usr/bin/env bash
# Publish a build folder (decks, reports, review samples) to Ethan's Google Drive, in
# "Cloze Enough/Deck builds/<out or out_noaudio>/<code>/", so Claude can read it with the Drive
# connector. The GitHub repo is public and built decks are paid content, so builds never go to git
# or to Actions artifacts.
#
# Needs the RCLONE_DRIVE_TOKEN secret (the token JSON from `rclone authorize "drive"`) and the
# DRIVE_BUILDS_FOLDER_ID variable (the "Deck builds" folder's ID). Without both, nothing is published.
# Each language folder is replaced as a whole; languages this run did not build are left alone.
# Loose media/ folders are skipped because the audio is already inside each .apkg.
set -euo pipefail
src="$1"; msg="$2"
[ -d "$src" ] || { echo "no $src folder, skipping"; exit 0; }
if [ -z "${RCLONE_DRIVE_TOKEN:-}" ] || [ -z "${DRIVE_BUILDS_FOLDER_ID:-}" ]; then
  echo "::warning::Not publishing $src: set the RCLONE_DRIVE_TOKEN secret and DRIVE_BUILDS_FOLDER_ID variable."
  exit 0
fi
command -v rclone >/dev/null || { sudo apt-get update -qq && sudo apt-get install -y -qq rclone >/dev/null; }
export RCLONE_CONFIG_GDRIVE_TYPE=drive
export RCLONE_CONFIG_GDRIVE_SCOPE=drive
export RCLONE_CONFIG_GDRIVE_TOKEN="$RCLONE_DRIVE_TOKEN"
export RCLONE_CONFIG_GDRIVE_ROOT_FOLDER_ID="$DRIVE_BUILDS_FOLDER_ID"
dest="gdrive:$(basename "$src")"
for d in "$src"/*/; do
  [ -d "$d" ] || continue
  code=$(basename "$d")
  rclone sync "$d" "$dest/$code" --exclude "media/**" --drive-use-trash=false --retries 5 --stats-log-level NOTICE
done
# top-level files (build_log.txt, data_summary.txt) plus a note saying which run this is
echo "Build: $msg ($(date -u +%Y-%m-%dT%H:%MZ))" > "$src/BUILD.txt"
rclone copy "$src" "$dest" --max-depth 1 --retries 5
echo "published $src to Google Drive (Deck builds/$(basename "$src"))"
