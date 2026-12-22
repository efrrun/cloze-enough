#!/usr/bin/env bash
# Word files that hold most of a deck are kept in the repo encrypted (overrides/*.tsv.enc), with the key in WORD_FILES_KEY.
#   word_files.sh unlock          decrypts every .enc file next to it (skipped without a key)
#   word_files.sh lock FILE...    encrypts the given .tsv files
set -euo pipefail
cipher=(openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:WORD_FILES_KEY)
cd "$(dirname "$0")/../pipeline/overrides"
case "${1:-}" in
  unlock)
    if [ -z "${WORD_FILES_KEY:-}" ]; then echo "No WORD_FILES_KEY: encrypted word files stay locked"; exit 0; fi
    for f in *.tsv.enc; do [ -e "$f" ] || continue; "${cipher[@]}" -d -in "$f" -out "${f%.enc}"; echo "Unlocked ${f%.enc}"; done ;;
  lock)
    shift
    for f in "$@"; do f=$(basename "$f"); "${cipher[@]}" -in "$f" -out "$f.enc"; echo "Locked $f"; done ;;
  *) echo "usage: $0 unlock | lock FILE..." >&2; exit 2 ;;
esac
