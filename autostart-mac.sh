#!/bin/sh
# Starts the PhoneBox Web helper when you log in to this Mac, and keeps it running (it is restarted if it stops).
#
#   ./autostart-mac.sh            turn it on (and start the helper now)
#   ./autostart-mac.sh --remove   turn it off (and stop the helper)
#
# The helper's output goes to ~/Library/Logs/PhoneBox Web.log. Moving this folder breaks the login item: run the
# script again from the new place.
set -eu
cd "$(dirname "$0")"
here="$(pwd)"
label="net.phonebox-web.helper"
plist="$HOME/Library/LaunchAgents/$label.plist"
log="$HOME/Library/Logs/PhoneBox Web.log"
uid="$(id -u)"

stop() {
  launchctl bootout "gui/$uid/$label" 2>/dev/null || launchctl unload "$plist" 2>/dev/null || true
}

if [ "${1:-}" = "--remove" ]; then
  stop
  rm -f "$plist"
  echo "PhoneBox Web no longer starts at login, and the helper is stopped."
  exit 0
fi

python="$(command -v python3 || true)"
[ -n "$python" ] || { echo "Python 3 is needed (xcode-select --install)."; exit 1; }
[ -f "$here/panel/index.html" ] || { echo "The built panel is missing in $here/panel."; exit 1; }

xml() { printf '%s' "$1" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g'; }
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>$(xml "$python")</string>
    <string>$(xml "$here/helper/phonebox_web.py")</string>
    <string>--no-browser</string>
  </array>
  <key>WorkingDirectory</key><string>$(xml "$here")</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$(xml "$log")</string>
  <key>StandardErrorPath</key><string>$(xml "$log")</string>
</dict>
</plist>
EOF

stop
launchctl bootstrap "gui/$uid" "$plist" 2>/dev/null || launchctl load "$plist"
echo "PhoneBox Web now starts at login. Setup page: http://127.0.0.1:8780/setup  (log: $log)"
