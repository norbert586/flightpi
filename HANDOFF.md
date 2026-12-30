# Handoff

Read this first if you're picking the project up in a new session.

## Where things stand

- `flightpi-v2` is the working branch. `main` is the first version; don't change it without being asked.
- See `README.md` for the layout and how to run it with a pretend screen.
- The version with the old amber screens (`6dadba9`) runs on the real Pi with live flight data and WiFi.
  Not proven there yet: the picture on the screen, the PIN, the setup hotspot, and starting after a restart.
- The new screens (the **panel** design) are on `flightpi-v2`. The Pi gets them when the owner presses Update.

## Next steps, in order

Each step ends with the owner saying yes before the next one starts.

1. **Done, 2026-12-30: reach the Pi over SSH.** `ssh flightpi` from the owner's PC logs in with a key, no password.
   The user and the Pi's name are both `airpi`. The Pi is on the owner's new WiFi and the first version is running.
   `deploy/wifi-card.ps1` did this through the memory card.
2. **Done, 2026-12-29: look before changing anything.** Debian 13, 25 GB free, a finished backup of the card on the
   owner's PC. Don't drop the git stash in `~/flightpi` on the Pi: it has the only copy on the Pi of about 33,000 flights
   from December 2025 to March 2026 that the live log is missing.
3. **Done, 2026-12-29: install.** `sudo` doesn't ask for a password. Still open: the owner hasn't said what the screen
   shows, and the location is still their old home until they set the new one on the settings page.
4. **Build the new design:** built, tested and on `flightpi-v2`. Left to do: update the Pi with the Update button to
   prove that path works, then ask the owner what the screen shows.
5. **Features:** the owner has a list. Sort it into small batches.
   It has to work on any WiFi, wherever the owner lives. Prove the setup hotspot on the real Pi first.
6. **Prove it:** three days running, 20 plug pulls.
7. **The case:** measure the parts, model it, print a test piece first.

Don't run Claude Code on the Pi itself: it has 512 MB of memory and Claude Code needs 4 GB. Run it on the PC and use SSH.

## The design

Open `design/*.svg` in a browser. They're drawn at the screen's own size, 320 x 240, with one-pixel lines.
`design/draw_reference.py` is the script that drew them, kept for exact positions; it isn't part of the program.

- **panel**: blue-grey instrument panel with recessed black windows and engraved titles. Recommended.
- **glass**: the map fills the screen, with a compass ring and a narrow column of values.
- **panel-clear**, **panel-no-data**: no plane nearby, and flight data stopped.

What the owner asked for, in short:

- One screen: a small radar map, the flight number on top, basic info. No flipping between screens.
- High-end cockpit instrument: sharp thin lines, fine scales, real detail. Not a toy, not cluttered.
- **No motion for show.** Things change only when the data does.
- Colors have jobs: warm white for names, soft green for live values and the tracked plane, blue for the route,
  dim gold for roads, amber only when something is wrong.
- The web page is for settings only and stays plain.
- Explain things in short, plain words.

| Color | Panel | Glass |
| --- | --- | --- |
| Ground | `#38465A` | `#070C13` |
| Window | `#05080C` | |
| Edge light / dark | `#66788F` / `#18202A` | |
| Names | `#ECEDE8` | `#F1F0EA` |
| Live values | `#A9E6C1` | `#A9E6C1` |
| Tracked plane | `#7BE0A6` | `#7BE0A6` |
| Route | `#8CCBE2` | `#86C5DE` |
| Water / shoreline | `#0D2433` / `#33708F` | `#0D2636` / `#3B7E9D` |
| Main roads | `#54472B` | `#6E5A33` |
| Trouble | `#F0A53C` | `#F0A53C` |

Type: Saira Condensed (names and values) and Saira Semi Condensed (labels), both under the Open Font License.
They're in `pibase/fonts/`.

Map: `apps/flights/map.json` has shoreline, rivers, border and roads for the Detroit region as longitude
and latitude. Shoreline, rivers and border come from GSHHG (LGPL); roads from Natural Earth (public domain). Credit both.
The Pi draws the map once for its own location and keeps it.

## Good to know

- The settings page only answers on the home network. Changes need the PIN shown on the screen.
- adsb.fi allows one request a second and personal use only; errors count against you. adsb.lol is the backup, 500 a day.
- The old code on `main` contains an exact location in public. The owner knows; removing it means rewriting history,
  so ask first.
