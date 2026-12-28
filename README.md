# LG

The living-room LG TV (43UQ7590PUB, webOS 22), and data for the wall panel.

**The TV dashboard was retired on December 28, 2026**: it was too slow and buggy on the TV. The dashboard lives on
the wall panel ([keithmur82/iPad-mini-panel](https://github.com/keithmur82/iPad-mini-panel)). What's left here:

- **`tv-app/`**: **Mode Helper** (`com.keith.tvdash` 2.x), a small background helper on the TV. When the home
  mode changes to Watch TV with an app (the Set Mode shortcut's `app=`, or the panel's Watch TV buttons) it opens
  Sling, Hulu, Netflix or Apple TV; Watch TV with no app opens the TV's home screen. Every other mode leaves the TV
  alone, and a change made while the TV was off is ignored. It starts itself after a restart (a persistent activity
  every 5 minutes); opening the Mode Helper app shows what it's doing. `tv_install.py` is the Pythonista installer.
  Package with `python3 tv-app/build_ipk.py` after bumping the version in `app/appinfo.json` and
  `service/package.json`; `tv_install.py` installs whatever `latest.json` names if it's newer, resets the Developer
  Mode timer, and starts the helper.
- **`data/headlines.json`** and **`data/apod.json`**: written every 30 minutes by `.github/workflows/headlines.yml`
  (`scripts/headlines.py`, `scripts/apod.py`) from **`feeds.txt`** (one `Name | URL` per line). The wall panel and
  The Brain read them. Don't edit the JSON by hand.
- **`media/`**: the fireplace the wall panel plays in Reading mode (`fireplace.mp4`, a 49-second loop made by
  `scripts/fireplace/film.py` from a [Mixkit clip](https://mixkit.co/free-stock-video/a-fireplace-lit-at-christmas-time-2707/),
  Stock Video Free License).
- **`index.html`**: a note that the dashboard moved. The old page and its builds are in the git history (before
  December 28, 2026) if they're ever wanted.
