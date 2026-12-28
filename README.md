# LG

Dashboard for the living-room LG TV (43UQ7590PUB, webOS 22).

- **`index.html`**: the dashboard: clock, Somerville weather, the 83 → Red Line
  commute with MBTA alerts, NASA (picture of the day, Earth from DSCOVR, asteroids,
  space weather) and rotating headlines. Served by GitHub Pages at
  https://keithmur82.github.io/LG/ and loaded by the TV app.
- **`feeds.txt`**: the headline sources, one `Name | URL` per line. Edit and push;
  the Headlines workflow picks it up.
- **`data/headlines.json`**: written every 30 minutes by
  `.github/workflows/headlines.yml` (`scripts/headlines.py`). Don't edit by hand.
- **`tv-app/`**: the webOS app that shows the page full screen, its source, and
  `tv_install.py`, the Pythonista installer. `tv-app/service/` is a small background
  service packaged with it (1.1.0+) that reopens the dashboard when the TV turns on;
  since 1.4.0 it also starts itself when the TV boots (a persistent boot activity),
  so a power cut or unplug doesn't leave it off. Its status shows at the bottom of
  the app's Settings, including "starts at boot". Package with
  `python3 tv-app/build_ipk.py` (or `ares-package app service`).

Updating:
- Changes to `index.html` (the page) need nothing on the TV: GitHub Pages
  publishes them and the app loads the page.
- Changes to the TV app itself: bump the version in `app/appinfo.json` and
  `service/package.json`, then run `python3 tv-app/build_ipk.py`, which builds the
  `.ipk` in `tv-app/` and points `tv-app/latest.json` at it. Then run `tv_install.py` in Pythonista. It
  downloads whatever `latest.json` names, installs it only if it's newer than
  what the TV has, and resets the Developer Mode timer either way. It also
  starts the background helper (needed after a full TV restart only if the boot
  start is refused; see Settings), and replaces
  itself with `tv-app/tv_install.py` from main whenever that changes.

Reading mode shows a real, filmed fireplace with crackling sound and a small digital clock. `media/fireplace.mp4` is a
49-second loop made by `scripts/fireplace/film.py` from a [Mixkit clip](https://mixkit.co/free-stock-video/a-fireplace-lit-at-christmas-time-2707/)
(Stock Video Free License). A webOS app plays one video at a time and the TV app's keep-awake
video holds it, so the page asks the TV app (1.5.0+) to play the fire behind it and turns see-through; in a
browser or an older TV app the still `media/fireplace.jpg` shows instead. LG's player pauses whenever a video starts
over, so app 1.5.2+ feeds it `media/fireplace-loop.mp4` (one pass) endlessly through Media Source, and falls back to
`fireplace.mp4` if that fails. That video is always muted, so the page
plays `media/crackle.mp3` (mixed by `scripts/fireplace/crackle.sh` from two Mixkit sound effects) itself through
Web Audio. `CRACKLE_VOLUME` in `index.html` sets how loud it is; if the TV refuses to play it, "sound blocked" shows
beside the date. The drawn fire this replaced came from `scripts/fireplace/compose.py` and `fire.c`.

Settings (location, MBTA stops, NASA key, headline paging) are at the top of the
script in `index.html`.

Four looks, picked by `THEME_DEFAULT` in `index.html` or by adding `?theme=` to the
address in the TV app: `core` (the default), `console` (instrument panel), `terminal`
(green phosphor screen) and `panel` (matches the wall panel).

`core` is a ship's-computer wall: a big clock, an animated core panel (its meters and
ring show the next Red Line and 83 bus and the chance of rain), a status column, a card
that changes with the mode, and the headlines as a ticker. Each mode has its own colours
and card: Morning (what to wear and the day hour by hour), Working (forecast), Evening
(tomorrow plus the NASA picture), Night (dimmed, slower, tomorrow), Away, Movie (dimmed,
motion stopped) and Watch TV (the picker). An MBTA alert on the 83 or the Red Line turns
it red until it clears. It reads the same data as the other looks; nothing extra is fetched.

Home mode: the page watches the current mode in the Home Supabase project
(`current_mode`, changed by the `set-mode` function) and shows it as the MODE chip.
The mode is also set on `<html data-mode="...">` for per-mode layouts.

Morning mode (set at 6:45 AM on weekdays by a pg_cron job in the Home project) swaps
in its own layout: clock, weather with a "what to wear" line and an hourly strip, the
commute, headlines, and the NASA picture of the day. The TV app's helper (1.2.0+)
also brings the dashboard to the front when the mode changes, even over Sling or Hulu
(1.3.0+: every mode except Movie, checked every 2 s since 1.3.1; a Watch TV change that names an app opens that app).

Watch TV mode shows a picker (Sling TV, Hulu, Netflix, Apple TV, Dashboard) and,
when the mode is set with an app (`set-mode?app=netflix`), opens that app straight
away. The TV app (1.0.2+) does the launching; the page asks it over postMessage.

On the TV: press **OK** for Reload / Settings.
