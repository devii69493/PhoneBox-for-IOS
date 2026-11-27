# PhoneBox for iOS (web app)

[PhoneBox](https://github.com/ersinkoc/phonebox) turns an old phone into a desk panel for a computer: PC stats,
music, AI coding sessions and touch controls. Its phone app is for Android, and its experimental iOS app needs
iOS 16 and Xcode.

This repository puts the same panel on an **iPhone SE (1st generation)**, which stops at iOS 15, as a **web app**:
it opens in Safari (or Chrome) and, added from Safari, runs full screen from the Home Screen. Nothing is installed on the iPhone.

```
iPhone Safari  ──Wi-Fi──▶  helper on your Mac  ──▶  PhoneBox desktop agent
```

## Why a helper is needed

The PhoneBox agent only answers a phone over an encrypted connection whose certificate the phone app checks
itself, with a key handed out at pairing. A web page can do neither. The helper is a small program that runs on
the Mac next to PhoneBox: it pairs with the agent the way a phone does, keeps the key on the Mac, serves the panel
to the iPhone and passes the panel's requests on.

## Set it up (Mac)

You need the [PhoneBox desktop agent](https://github.com/ersinkoc/phonebox#quick-start) installed and running,
and the Mac and the iPhone on the same Wi-Fi network.

1. **Get this repository** onto the Mac (green **Code** button › **Download ZIP**, then unzip).
2. **Start the helper:** double-click `start.command`. If macOS refuses to open it, right-click it and choose
   **Open**. It needs Python 3; if the window says it is missing, run `xcode-select --install` in Terminal once.
   The setup page opens in your browser (`http://127.0.0.1:8780/setup`).
3. **Link the helper to PhoneBox** (step 1 on the setup page):
   - open the PhoneBox settings at `http://127.0.0.1:8765`;
   - under **General › Wi-Fi & Tailscale**, switch on **Let the phone connect without the USB cable**, click
     **Save**, then **Restart to apply**;
   - choose **Pair a phone over Wi-Fi**, copy the pairing link and paste it into the setup page within five
     minutes. The check code on both pages should match.
4. **On the iPhone:** point the Camera at the QR code on the setup page (or type the address into Safari).
   Tap **Share › Add to Home Screen**, open **PhoneBox** from the Home Screen and enter the six-digit code
   from the setup page.

**Using Chrome?** On the Mac, the setup page works in Chrome as it is. On the iPhone, the panel also runs in
Chrome (or Firefox or Edge): open the address, tap **Continue** and enter the code. Only the Home Screen
full-screen app needs Safari, because on iOS 15 no other browser can add a page to the Home Screen.

**Start it at login (recommended):** run `./autostart-mac.sh` once in Terminal from this folder. The helper then
starts whenever you log in and restarts itself if it stops, so no window needs to stay open. Turn it off with
`./autostart-mac.sh --remove`. Its log is in `~/Library/Logs/PhoneBox Web.log`.

The panel then shows the pages you design in the PhoneBox settings (**Pages**). Keep the helper window open
while you use the panel.

### On the iPhone

- **Megadeth theme** (the default): riveted black-steel cards with a blood-red edge, chrome clock and numbers,
  metal lettering, barbed wire, red smoke, and *Megadeth* in place of the PhoneBox name (start-up screen, menu,
  Home Screen name and icon). The start-up screen and menu show a Megadeth *album of the day* with its cover, and
  the album's title sits faded behind the pages. The iPhone's pages are named after songs: Peace Sells, Symphony
  of Destruction, Rust in Peace, Hangar 18, Holy Wars and Sweating Bullets. Switch to PhoneBox's original look
  under **Theme** in the menu.
  No band artwork is stored in this project: the barbed wire, rivets and icon are drawn here, the headline face is
  Metal Mania (SIL Open Font License, bundled), and album covers are looked up in Apple's public iTunes catalogue by
  the helper when first shown and kept only in its settings folder on the Mac.
- **AI page:** Claude only; Codex is left out of the quota cards, the clock's status line and the sessions list.
- **The menu:** the **⋯** button in the bottom-right corner (or a three-finger tap): album of the day, theme, keep
  the screen awake, reload, disconnect.
- **Pages made for the iPhone:** Home, System, Music, AI, Focus and Controls, laid out for the small upright screen
  so nothing is cramped or half empty. The helper calls every iPhone `iphone`, and PhoneBox's **Settings › Phones**
  gives that device these six `iph-*` pages; edit them under **Pages** like any other.
- **Network speed in Mbps** (megabits per second, as speed tests and internet plans count it). PhoneBox itself
  shows MB/s (megabytes, 8 times smaller); switch back under **Network speed** in the menu.
- **Connection banner:** if the Mac drops off the network, a banner says so and disappears once it is back.

- **Three-finger tap** opens a small menu: keep the screen awake, reload, disconnect.
- **Keeping the screen on:** the reliable way is **Settings › Display & Brightness › Auto-Lock › Never** with the
  phone on a charger. The menu's *Keep the screen awake* does it from the page instead, by playing a silent
  video, which pauses music playing on the iPhone itself.
- Turn the phone sideways for the landscape layout; both orientations work.

## What works and what does not

Verified here, in a desktop browser at the iPhone SE's screen size (320 × 568 points), not on a real iPhone:

- the converted panel lays out the same as the original on all 30 demo pages, in both orientations;
- the whole flow against a stand-in agent: linking, the code screen, the panel loading its data through the
  helper, rotation, reload, disconnect;
- 20 automated tests of the helper (`python3 -m unittest discover -s tests`).

**Not yet verified:** a real iPhone SE on iOS 15, and the real PhoneBox agent (it could not be run where this was
built; the helper follows the pairing and request rules of PhoneBox's own iOS app). Please treat the first run
as the test, and report what you see.

Known limits:

- **iOS 15 is required** (Settings › General › Software Update; the iPhone SE 1st generation goes up to 15.8).
- **Home network only, unencrypted.** The iPhone talks to the helper over plain HTTP, because Safari cannot be
  made to trust a home-made certificate from a web page. Anyone on your Wi-Fi who could capture traffic could
  read the panel's data and the iPhone's access cookie. Use it on a network you trust, not on public Wi-Fi.
- **Updates arrive by polling**, like PhoneBox's own iOS app, so they are a little slower than on Android.
- **Phone-only features are absent:** the iPhone's battery and sensors, haptics, dictation, camera widgets,
  volume-key page flipping, Wake-on-LAN and switching between computers.
- **A few colours are approximated** on iOS 15 where the panel mixes colours in a way Safari 15 cannot (tinted
  card backgrounds and borders become a neutral tint).

## How it is built

`panel/` is generated from the upstream PhoneBox panel by `tools/build.mjs`; it is committed so the Mac needs
only Python. The build changes what Safari 15 lacks and nothing else:

| Upstream uses | Safari 15 | The build |
|---|---|---|
| CSS container queries and `cq` units | from 16.0 | rewrites them to custom properties and attributes that `web/shell/cq.js` keeps up to date |
| `color-mix()` | from 16.2 | a plain fallback, the original kept behind `@supports` |
| a RegExp lookbehind | from 16.4 | built without it when the engine refuses it |
| `overflow: clip`, `100vh`, unprefixed properties | partly | fallbacks and prefixes |

To rebuild, for example for a newer PhoneBox:

```sh
tools/fetch-upstream.sh          # or: tools/fetch-upstream.sh main
cd tools && npm install && node build.mjs
cd .. && python3 -m unittest discover -s tests
```

```
helper/phonebox_web.py   the helper (Python standard library only)
helper/qr.py             QR code for the iPhone's address
helper/pages/            the setup page (Mac) and the code page (iPhone)
web/shell/               what is added around the panel: container queries, iPhone behaviour, icons
tools/                   the build
tests/                   helper tests with a stand-in agent
panel/                   the built panel (generated)
```

Helper options: `python3 helper/phonebox_web.py --help` (`--port`, `--address`, `--device`, `--pair LINK`, `--no-browser`).

## Security

- The agent's key is stored only on the Mac, in `~/Library/Application Support/PhoneBox Web/config.json`,
  readable by your user only. The iPhone never receives it.
- The helper talks to the agent only when the agent's certificate matches the fingerprint in the pairing link.
- An iPhone must enter a six-digit code from the setup page. A code works once, changes every five minutes and
  is replaced after five wrong tries.
- The setup page opens only on the Mac itself.
- The helper forwards only the panel's own requests (`GET` and `POST` under `/agent/`); the agent then applies
  its own list of what a phone may do.

## Credits and licence

The panel is [PhoneBox](https://github.com/ersinkoc/phonebox) by Ersin KOÇ, MIT licensed. This project is not
affiliated with it. The helper, shell and build here are MIT licensed too; see [LICENSE](LICENSE).
