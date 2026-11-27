#!/bin/sh
# PhoneBox Web installer for macOS and Linux. Run it as yourself (not with sudo):
#
#   curl -fsSL https://raw.githubusercontent.com/devii69493/PhoneBox-for-IOS/main/install.sh | sh
#
# It downloads the latest release from GitHub, checks it against the release's SHA256SUMS, puts it in your user
# folder, starts the helper and sets it to start when you log in. Running it again updates it; your pairing and
# connected iPhones are kept. Nothing outside your user folder is changed.
#
# Environment (optional): PBW_VERSION=v1.0.0 picks a release; PBW_DIR=/some/folder installs there;
# PBW_NO_START=1 installs without starting anything.
set -eu

REPO="devii69493/PhoneBox-for-IOS"
say() { printf '%s\n' "$*"; }
die() { printf 'PhoneBox Web: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

[ "$(id -u)" != 0 ] || die "do not run this with sudo or as root: PhoneBox Web runs as you."
have curl || die "curl is needed."
have unzip || die "unzip is needed (for example: sudo apt install unzip)."
have python3 || {
  if [ "$(uname -s)" = Darwin ]; then die "Python 3 is needed: run  xcode-select --install  then run this again."; fi
  die "Python 3 is needed (for example: sudo apt install python3)."
}
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || die "Python 3.8 or newer is needed."

case "$(uname -s)" in
  Darwin) base="$HOME/Library/Application Support/PhoneBox Web" ;;
  *) base="${XDG_DATA_HOME:-$HOME/.local/share}/phonebox-web" ;;
esac
app="${PBW_DIR:-$base/app}"

tag="${PBW_VERSION:-}"
if [ -z "$tag" ]; then
  tag="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
    | python3 -c 'import json, sys; print(json.load(sys.stdin)["tag_name"])')" || die "could not find the latest release on GitHub."
fi
ver="${tag#v}"
printf '%s' "$ver" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "unexpected version '$tag'."
say "PhoneBox Web $ver"

tmp="$(mktemp -d "${TMPDIR:-/tmp}/phonebox-web.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
zip="PhoneBox-Web-$ver.zip"
url="https://github.com/$REPO/releases/download/v$ver"
say "  downloading $zip ..."
curl -fsSL --proto '=https' -o "$tmp/$zip" "$url/$zip" || die "the download failed: $url/$zip"
curl -fsSL --proto '=https' -o "$tmp/SHA256SUMS.txt" "$url/SHA256SUMS.txt" || die "the checksums could not be downloaded."
want="$(awk -v f="$zip" '$2 == f || $2 == "*" f { print $1 }' "$tmp/SHA256SUMS.txt")"
if have shasum; then got="$(shasum -a 256 "$tmp/$zip" | cut -d' ' -f1)"; else got="$(sha256sum "$tmp/$zip" | cut -d' ' -f1)"; fi
[ -n "$want" ] && [ "$want" = "$got" ] || die "the download does not match the release checksum. Nothing was installed."
say "  checksum OK"

unzip -q "$tmp/$zip" -d "$tmp/unpacked"
src="$tmp/unpacked/PhoneBox-Web-$ver"
[ -f "$src/helper/phonebox_web.py" ] && [ -f "$src/panel/index.html" ] || die "the download is incomplete."
mkdir -p "$(dirname "$app")"
rm -rf "$app.new" "$app.old"
cp -R "$src" "$app.new"
if [ -d "$app" ]; then mv "$app" "$app.old"; fi
mv "$app.new" "$app"
rm -rf "$app.old"
say "  installed in $app"

if [ "${PBW_NO_START:-}" = 1 ]; then
  say "Not started (PBW_NO_START=1). Start it with:  python3 \"$app/helper/phonebox_web.py\""
  exit 0
fi

# starts the helper now and whenever you log in (macOS launchd / systemd user service / autostart entry)
python3 "$app/helper/phonebox_web.py" --autostart on

setup="http://127.0.0.1:8780/setup"
i=0
while [ $i -lt 20 ] && ! curl -fs -o /dev/null "$setup/status"; do sleep 0.5; i=$((i + 1)); done

if ! curl -fs -o /dev/null --max-time 2 "http://127.0.0.1:8765/api/info"; then
  say ""
  say "The PhoneBox desktop app is not running on this computer. Install it first:"
  say "  curl -fsSL https://raw.githubusercontent.com/ersinkoc/phonebox/main/setup.sh | bash -s -- --no-phone"
fi
say ""
say "Done. Finish the setup at $setup"
if [ "$(uname -s)" = Darwin ]; then open "$setup" >/dev/null 2>&1 || true
elif have xdg-open && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then (xdg-open "$setup" >/dev/null 2>&1 &) || true; fi
