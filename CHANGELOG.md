# Changelog

## 1.0.0

The first release.

**The panel on the iPhone**
- PhoneBox's phone panel (built from PhoneBox 0.9.31) running in Safari on iOS 15, rebuilt for Safari 15: container
  queries, `color-mix()`, a RegExp lookbehind and other newer features replaced.
- Pages made for the iPhone: six pages that fill a 4-inch screen upright, created from the setup page.
- Music page: now playing, up next (Spotify), shuffle and repeat, and a sleep timer.
- Night mode on a schedule, network speed in Mbps, a banner while the computer cannot be reached, a menu button,
  optional screen keep-awake, Add to Home Screen support with name and icon.
- Optional Megadeth fan theme (unofficial): black steel, chrome, barbed wire, metal lettering, a start-up screen and
  an album of the day with its cover, and song-named pages.

**The helper**
- Pairs with the PhoneBox desktop app like a phone (certificate pinning) and forwards only the panel's requests.
- Setup page: one-click link with PhoneBox, one-click iPhone pages, six-digit codes for iPhones, QR code, default
  look, start at login, keep the Mac awake, update notice.
- Starts at login on macOS (launchd), Linux (systemd user service or autostart entry) and Windows (Startup folder).
- Installers for macOS/Linux and Windows that check the release checksum.
- Python standard library only; a CI workflow for macOS, Windows and Linux is included (docs/github-ci.yml).
