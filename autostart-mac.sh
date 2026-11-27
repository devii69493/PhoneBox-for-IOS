#!/bin/sh
# Starts the PhoneBox Web helper when you log in (macOS or Linux), and keeps it running.
#
#   ./autostart-mac.sh            turn it on (and start the helper now)
#   ./autostart-mac.sh --remove   turn it off (and stop the helper)
#
# The same as  python3 helper/phonebox_web.py --autostart on|off  (which also works on Windows). The setup page has
# the same switch. Moving this folder breaks the login item: run this again from the new place.
set -eu
cd "$(dirname "$0")"
command -v python3 >/dev/null 2>&1 || { echo "Python 3 is needed (xcode-select --install)."; exit 1; }
if [ "${1:-}" = "--remove" ]; then
  exec python3 helper/phonebox_web.py --autostart off
fi
exec python3 helper/phonebox_web.py --autostart on
