# FlightPi

A desk instrument that shows the planes around you. A small radar map marks them all, and the closest
one gets its flight number, route, height, distance and speed, like a panel in a cockpit.

Runs on a Raspberry Pi Zero 2 W with a Waveshare 2 inch LCD.

## Install

On the Pi, with Raspberry Pi OS Bookworm or newer:

    curl -fsSL https://raw.githubusercontent.com/norbert586/flightpi/flightpi-v2/install.sh | sudo bash

It keeps your location and flight log from the first FlightPi, turns the old version off, and starts
by itself from then on. Running it again is safe and repairs a broken install.

## Use

- **Settings:** open the address shown on the screen from a phone on the same WiFi. Changing anything
  asks for a PIN, which appears on the screen.
- **No WiFi:** after a minute it makes its own hotspot and shows a code to scan.
- **New WiFi and no way in:** put the Pi's memory card in a Windows PC and run `deploy/wifi-card.ps1`. It adds the WiFi
  and an SSH login key, which the Pi picks up the next time it starts.
- **Updates:** tap Update on the Tools page. A version that keeps crashing is undone automatically.
- **Something's wrong:** get the debug report from the Tools page.

North is up on the map, and the cross in the middle is you. The map reaches 40 miles. Nothing moves until new flight
data arrives. If the data stops, the values turn grey and amber says why.

The map has lines for the Detroit area only. Anywhere else, it marks the nearest airports instead.

## How it's laid out

| Folder | What it is |
| --- | --- |
| `pibase/` | The reusable part: screen, drawing, WiFi, settings, web page, updates |
| `apps/flights/` | The plane display |
| `web/` | The settings page. `demo-api.js` has dummy data, `pi-api.js` talks to the Pi |
| `deploy/` | Startup service, permissions and the automatic rollback |
| `tests/` | Pretend WiFi and flight services, so everything can be tested without a Pi |

## Start a new project on the same base

1. Make `apps/yourproject/__init__.py` with a class called `App`. The top of
   `apps/flights/__init__.py` lists the few functions it needs.
2. Add `FLIGHTPI_APP=yourproject` to `/etc/flightpi.env` on the Pi.

## Work on it without a Pi

    pip install -r requirements-dev.txt
    python3 -m pytest
    python3 -m pibase --fake-screen screen.png --state /tmp/flightpi --port 8080

The last line runs the real thing and keeps saving the screen to `screen.png`. `design/` has the pictures the
screens were built from.

## Thanks

Flight data: [adsb.fi](https://adsb.fi) and [adsb.lol](https://adsb.lol), for personal use.
Routes: [adsbdb](https://www.adsbdb.com). Airports: [OurAirports](https://ourairports.com/data/).
Map: shoreline, rivers and border from [GSHHG](https://www.soest.hawaii.edu/pwessel/gshhg/) (LGPL), roads from
[Natural Earth](https://www.naturalearthdata.com).
Lettering: Saira (`pibase/fonts/LICENSE.txt`).
