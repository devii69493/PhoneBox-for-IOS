# PhoneBox for iOS (web app)

**The [PhoneBox](https://github.com/ersinkoc/phonebox) desk panel on an older iPhone, in Safari.** PC stats, music,
AI coding sessions and touch controls for your computer, on an iPhone that cannot run the PhoneBox app, such as an
iPhone SE (1st generation) on iOS 15. Nothing is installed on the iPhone: add it to the Home Screen and it runs full
screen like an app.

<p align="center">
  <img src="docs/screenshots/original-home.png" width="240" alt="The panel with PhoneBox's own look">
  <img src="docs/screenshots/megadeth-home.png" width="240" alt="The panel with the Megadeth fan theme">
  <img src="docs/screenshots/megadeth-menu.png" width="240" alt="The panel's menu">
  <br><sub>Demo data. Left: PhoneBox's own look. Middle and right: the optional Megadeth fan theme and the menu.</sub>
</p>

```
iPhone (Safari)  --home Wi-Fi-->  PhoneBox Web helper  -->  PhoneBox desktop app
                                  (on your computer)        (on the same computer)
```

The PhoneBox desktop app only talks to phones it has paired with, over an encrypted connection a web page cannot
make. The **helper** is a small program next to it: it pairs with PhoneBox the way a phone does, keeps PhoneBox's
key on the computer, and serves the panel to the iPhone over your home network.

## Install

You need the [PhoneBox desktop app](https://github.com/ersinkoc/phonebox#quick-start) (Windows, macOS or Linux),
Python 3.8 or newer, and the computer and the iPhone on the same Wi-Fi.

**macOS or Linux**, in Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/devii69493/PhoneBox-for-IOS/main/install.sh | sh
```

**Windows**, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/devii69493/PhoneBox-for-IOS/main/install.ps1 | iex
```

The installer downloads the latest release, checks its SHA-256 checksum, installs it in your user folder, starts
the helper, sets it to start when you log in, and opens the setup page. Run it again to update; your pairing and
iPhones are kept. Read the scripts first if you like: [install.sh](install.sh) · [install.ps1](install.ps1).

Without the installer: download the zip from the [latest release](https://github.com/devii69493/PhoneBox-for-IOS/releases/latest),
unzip it and run `python3 helper/phonebox_web.py` (on a Mac you can double-click `start.command`).

## Set up (about two minutes)

Everything happens on the setup page, `http://127.0.0.1:8780/setup` on the computer:

1. **Link with PhoneBox.** One button: it switches on PhoneBox's Wi-Fi pairing if needed (PhoneBox restarts once)
   and links. You can also paste a pairing link from PhoneBox by hand.
2. **Give the iPhone its own pages.** One button: six pages laid out for a small upright screen (home, system,
   music, AI, focus, controls). Your other pages and phones are not changed, and PhoneBox's settings are backed up
   first.
3. **Open it on the iPhone.** Scan the QR code with the iPhone's Camera, then enter the six-digit code shown.
   For a full-screen app, tap **Share › Add to Home Screen** in Safari and enter a fresh code in the app.

## On the iPhone

The **⋯** button in the bottom corner (or a three-finger tap) opens the menu.

| Feature | What it does |
|---|---|
| **Pages made for the iPhone** | Six pages that fill the 4-inch screen upright and work sideways too. Edit them in PhoneBox under **Pages** (their ids start with `iph-`). |
| **Music** | Now playing with cover art, up next (needs Spotify connected in PhoneBox), shuffle and repeat, and a sleep timer that fades the music out. |
| **Night mode** | Dims the panel every night (22:00–07:00 by default, change the times in the menu) or until switched off. |
| **Network speed in Mbps** | As speed tests and internet plans count it; PhoneBox's own MB/s is one tap away. |
| **Connection banner** | Says so when the computer cannot be reached, and when it is back. |
| **Keep the screen awake** | Optional; the most reliable way is Auto-Lock › Never in the iPhone's settings, on a charger. |
| **Themes** | PhoneBox's own look, or the Megadeth fan theme (below). |

### The Megadeth fan theme

An optional, **unofficial fan theme**: riveted black-steel cards with a blood-red edge, chrome clock and numbers,
metal lettering, barbed wire and red smoke. It adds a start-up screen and a Megadeth *album of the day* with its
cover, and can name the iPhone's pages after songs (Peace Sells, Symphony of Destruction, Rust in Peace, Hangar 18,
Holy Wars, Sweating Bullets). Choose it under **Settings › Look on the iPhone** on the setup page, or per iPhone in
its menu.

It is not affiliated with or endorsed by Megadeth; band, album and song names belong to their owners. No band
artwork is included in this project: the barbed wire, rivets and icon are drawn here, the headline face is
[Metal Mania](web/shell/metal-mania-OFL.txt) (SIL Open Font License), and album covers are looked up in Apple's
public iTunes catalogue by the helper when first shown and kept only on your computer.

## Good to know

- **Stays connected anywhere on your Wi-Fi**, upstairs included. The iPhone must be on the same network as the
  computer (not mobile data or a guest network), and the computer must stay on: on a Mac the helper keeps it from
  sleeping (the screen can still turn off), which you can switch off on the setup page.
- **Firewall:** the computer must accept connections on port 8780 from your home network. macOS and Windows ask the
  first time (allow it, on private networks); on Linux open it in ufw or firewalld if you use one.
- **iOS 15 or newer**, Safari or Chrome. Only Safari can add it to the Home Screen on iOS 15.
- **Updates arrive by polling**, so they can be a second behind the computer.
- **Not available** on the iPhone: its own battery and sensors, haptics, dictation, camera widgets, volume-key page
  flipping, Wake-on-LAN and switching between computers (these need the native PhoneBox app).

## Security

- PhoneBox's key stays on the computer, in the helper's settings file (readable by your user only):
  `~/Library/Application Support/PhoneBox Web/` on macOS, `%APPDATA%\PhoneBox Web\` on Windows,
  `~/.config/phonebox-web/` on Linux. The iPhone never receives it.
- The helper talks to PhoneBox only when PhoneBox's certificate matches the fingerprint it paired with.
- An iPhone must enter a six-digit code from the setup page. A code works once, changes every five minutes and is
  replaced after five wrong tries. The setup page only opens on the computer itself.
- The helper forwards only the panel's own requests; PhoneBox then applies its own rules for what a phone may do.
- **Home network only, unencrypted:** the iPhone talks to the helper over plain HTTP (Safari cannot be made to trust
  a home-made certificate). Use it on a network you trust, not public Wi-Fi.
- The helper contacts the internet only to check GitHub for a newer release (twice a day) and, with the fan theme,
  to fetch album covers from Apple.

## Helper options

```
python3 helper/phonebox_web.py [--port 8780] [--address NAME-OR-IP] [--device NAME] [--theme original|megadeth]
                               [--pair LINK] [--no-browser] [--log FILE] [--autostart on|off] [--verbose]
```

`--autostart on|off` sets up (or removes) starting at login: a launchd agent on macOS, a systemd user service (or an
autostart entry) on Linux, a script in the Startup folder on Windows. Uninstall: `--autostart off`, then delete the
app folder and the settings folder above.

## How it is built

`panel/` is PhoneBox's own phone panel, rebuilt by `tools/build.mjs` for Safari 15 (it is committed, so running the
helper needs only Python). The build changes only what Safari 15 lacks:

| PhoneBox uses | Safari 15 | The build |
|---|---|---|
| CSS container queries and `cq` units | from 16.0 | rewrites them to custom properties and attributes that `web/shell/cq.js` keeps up to date |
| `color-mix()` | from 16.2 | a plain fallback, the original kept behind `@supports` |
| a RegExp lookbehind | from 16.4 | built without it when the engine refuses it |
| `overflow: clip`, `100vh`, unprefixed properties | partly | fallbacks and prefixes |

```sh
tools/fetch-upstream.sh            # PhoneBox's sources, at the tested version (or: tools/fetch-upstream.sh main)
cd tools && npm ci && node build.mjs
cd .. && python3 -m unittest discover -s tests
sh tools/package.sh                # the release zip and checksums in dist/
```

```
helper/      the helper (Python standard library only): pairing, forwarding, setup page, autostart, covers
panel/       the built panel (generated)
web/shell/   what is added around the panel: iPhone behaviour, menu, themes, icons, font
tools/       the build and packaging
tests/       helper tests with stand-ins for PhoneBox (docs/github-ci.yml runs them on macOS, Windows and Linux)
```

## Credits and licence

The panel is [PhoneBox](https://github.com/ersinkoc/phonebox) by Ersin KOÇ, MIT licensed; this project is not
affiliated with it. Metal Mania is by Open Window, SIL Open Font License 1.1. Everything else here is MIT licensed;
see [LICENSE](LICENSE).
