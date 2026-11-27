#!/bin/sh
# Builds the release files in dist/: PhoneBox-Web-<version>.zip and SHA256SUMS.txt (what install.sh and install.ps1
# download). The version is the helper's VERSION. Run from anywhere:  sh tools/package.sh
set -eu
cd "$(dirname "$0")/.."
ver="$(python3 -c 'import re; print(re.search(r"^VERSION = .([0-9.]+).", open("helper/phonebox_web.py").read(), re.M).group(1))')"
name="PhoneBox-Web-$ver"
rm -rf dist && mkdir -p "dist/$name"
cp -R helper panel LICENSE README.md CHANGELOG.md start.command autostart-mac.sh install.sh install.ps1 "dist/$name/"
find "dist/$name" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "dist/$name" -name '.DS_Store' -delete
(cd dist && zip -qrX "$name.zip" "$name" && rm -rf "$name")
(cd dist && if command -v shasum >/dev/null; then shasum -a 256 "$name.zip"; else sha256sum "$name.zip"; fi > SHA256SUMS.txt)
cat dist/SHA256SUMS.txt
