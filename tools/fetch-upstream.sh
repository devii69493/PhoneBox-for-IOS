#!/bin/sh
# Fetches the PhoneBox sources the panel is built from into .upstream/ (ignored by git).
#   tools/fetch-upstream.sh            the commit this repository was last built and tested with
#   tools/fetch-upstream.sh main       a newer PhoneBox (rebuild, then run the tests)
set -e
cd "$(dirname "$0")/.."
REF="${1:-632b0285e2546428d2823cf240916bf58d3b2a50}"
if [ ! -d .upstream/.git ]; then
  git clone --filter=blob:none https://github.com/ersinkoc/phonebox .upstream
fi
git -C .upstream fetch origin
git -C .upstream checkout --detach "$REF" 2>/dev/null || git -C .upstream checkout --detach "origin/$REF"
echo "PhoneBox sources at $(git -C .upstream rev-parse --short HEAD). Now: cd tools && npm install && node build.mjs"
