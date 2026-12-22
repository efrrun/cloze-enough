#!/usr/bin/env bash
# Checks a running copy of the shop (local `pywrangler dev` or the live site).
# Usage: scripts/smoke_test.sh http://localhost:8787
set -euo pipefail
BASE="${1%/}"
fail=0

check() {  # check <expected status> <method> <path> [grep pattern]
  local want="$1" method="$2" path="$3" pattern="${4:-}"
  local body status extra=()
  body=$(mktemp)
  [[ "$method" == POST ]] && extra=(--data-urlencode "email=nobody@example.com")
  status=$(curl -s -o "$body" -w '%{http_code}' -X "$method" "${extra[@]}" "$BASE$path" || echo 000)
  if [[ "$status" != "$want" ]]; then
    echo "FAIL $method $path: got $status, want $want"; head -c 600 "$body"; echo; fail=1
  elif [[ -n "$pattern" ]] && ! grep -q "$pattern" "$body"; then
    echo "FAIL $method $path: missing '$pattern'"; head -c 600 "$body"; echo; fail=1
  else
    echo "ok   $method $path ($status)"
  fi
  rm -f "$body"
}

check 200 GET /healthz '"ok"'
check 200 GET / 'Cloze'
check 200 GET / 'data-deck-search'
check 200 GET /static/deck-search.js 'data-deck-search'
check 200 GET /decks/cantonese-spoken-2000 'More cards from this deck'
check 200 GET /decks/cantonese-spoken-2000 'Sources and credits'
check 200 GET /decks/cantonese-spoken-2000/credits 'Tatoeba'
check 200 GET /about 'About'
check 200 GET /terms 'clozeenough@gmail.com'
check 200 GET /privacy 'Privacy policy'
check 200 GET /refunds 'Refund policy'
check 200 GET /robots.txt 'Sitemap:'
check 200 GET /sitemap.xml '<urlset'
check 200 GET /static/style.css ':root'
check 200 GET /resend 'new download link'
check 200 POST /resend 'download link'
check 404 GET /download/not-a-real-token "isn't available"
check 404 GET /admin
check 404 GET /decks/not-a-deck
check 200 GET /api/me '"signed_in":false'
check 401 GET /api/study/cantonese-spoken-2000/queue
check 404 GET /auth/dev?email=a@example.com
check 200 GET /signin 'Sign in'
check 303 GET /account
check 200 GET /study/cantonese-spoken-2000 "data-autosample"
check 200 GET /api/study/cantonese-spoken-2000/sample "translation"
check 200 GET /static/study.js 'data-study'
exit $fail
