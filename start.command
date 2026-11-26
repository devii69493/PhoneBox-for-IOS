#!/bin/sh
# Double-click this file on a Mac to start the PhoneBox Web helper. Close the window (or press Ctrl+C) to stop it.
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is needed. Run:  xcode-select --install   then double-click this file again."
  read -r _
  exit 1
fi
exec python3 helper/phonebox_web.py "$@"
