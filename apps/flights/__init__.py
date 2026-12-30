"""FlightPi: the closest plane, with a small radar map of the sky around you.

This is the part you replace for a new project. The base calls:
  start(), stop()          run and stop any background work
  draw(now, online)        return a 320x240 picture; called `fps` times a second, so no waiting here.
                           Return the same picture again if nothing changed
  status(online)           a few facts for the web page and debug report
  alive()                  False if something got stuck, which restarts the app
"""

import json
import logging
import math
import threading
import time
from pathlib import Path

from . import screens
from .feed import Feed, bearing, miles, pick
from .history import History
from .lookup import Lookup

log = logging.getLogger("flights")


def airports_near(lat, lon, most=4):
    """Airports to mark where we have no map lines, big ones first, spaced apart: (code, bearing, miles)."""
    found = []
    for code, alat, alon, big in json.loads((Path(__file__).parent / "airports.json").read_text()):
        if abs(alat - lat) < 1 and abs(alon - lon) < 2:
            away = miles(lat, lon, alat, alon)
            if 6 < away < screens.REACH - 6:
                found.append((not big, away, code, bearing(lat, lon, alat, alon)))
    kept = []
    for _, away, code, way in sorted(found):
        x, y = screens.spot({"bearing": way, "miles": away})
        if all(abs(x - a) > 26 or abs(y - b) > 14 for a, b, _ in kept):
            kept.append((x, y, (code, way, away)))
    return tuple(place for _, _, place in kept[:most])


def place(lat, lon):
    """What the map needs to know about where we are."""
    if lat is None or lon is None:
        return None, None, ()
    return lat, lon, () if screens.covered(lat, lon) else airports_near(lat, lon)


class App:
    fps = 2            # how often to look for something new to show, not how often it changes
    FORGET_AFTER = 90  # seconds a plane stays up once data stops
    MOST = 24          # other planes on the map, closest first

    def __init__(self, core):
        self.core = core
        self.feed = Feed()
        self.lookup = Lookup()
        self.history = History(core.state_dir / "history.db")
        self._recent = self.history.recent(1)
        self._lock = threading.Lock()
        self._showing = None       # (plane, details)
        self._others = []
        self._here = place(None, None)
        self._drawn = None, None   # what the last picture was made from, and the picture
        self._seen_at = -1e9       # when data last arrived
        self._asked = (0, None)    # when we last asked, and the wait until the next time
        self._answered = False     # have we heard from the feed since starting
        self._beat = time.monotonic()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="flights", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def alive(self):
        return self._thread.is_alive() and time.monotonic() - self._beat < 180

    # ---------- background work ----------

    def _run(self):
        spot = None
        while not self._stop.is_set():
            wait = 2
            try:
                settings = self.core.settings
                now = (settings["lat"], settings["lon"], settings["radius_nm"])
                if now != spot:
                    spot, here = now, place(*now[:2])
                    with self._lock:
                        self._showing, self._others, self._here = None, [], here
                if None not in now and self.core.wifi.state == "online":
                    wait = self._update(*now)
                    self._asked = (time.monotonic(), wait)
                else:
                    self._asked = (0, None)
            except Exception:
                log.exception("flight update crashed")
                wait = 30
            # Sleep in short steps, so a new location or lost WiFi is noticed quickly.
            until = time.monotonic() + wait
            while not self._stop.is_set() and time.monotonic() < until:
                self._beat = time.monotonic()
                s = self.core.settings
                if (s["lat"], s["lon"], s["radius_nm"]) != spot:
                    break
                self._stop.wait(min(1, max(0, until - time.monotonic())))

    def _update(self, lat, lon, radius):
        planes, wait = self.feed.poll(lat, lon, radius)
        self._beat = now = time.monotonic()
        if planes is None:
            return wait
        with self._lock:
            before = self._showing and self._showing[0]
        plane = pick(planes, before)
        self._answered = True
        info = None
        if plane:
            info = self.lookup.details(plane)
            if self.history.add(plane, info):
                self._recent = self.history.recent(1)
        with self._lock:
            self._seen_at = now
            self._showing = plane and (plane, info)
            self._others = [p for p in planes if p is not plane][:self.MOST]
        return wait

    # ---------- for the base ----------

    def _current(self):
        with self._lock:
            age = time.monotonic() - self._seen_at
            if age > (200 if self.feed.error is None else self.FORGET_AFTER):  # the backup answers every 3 minutes
                self._showing, self._others = None, []
            return self._showing, self._others, self._here

    def _problem(self, online):
        if self.core.settings["lat"] is None or self.core.settings["lon"] is None:
            return "NO LOCATION", "Set your location on the settings page"
        if not online:
            return "NO WIFI", "WiFi lost. Trying again"
        if self.feed.error:
            return "NO DATA", self.feed.error
        return None

    def draw(self, now, online):
        """Works out what to show, and only makes a new picture if that's different from last time."""
        showing, others, here = self._current()
        problem = (self._problem(online) or ("", ""))[0]
        if showing:
            what = screens.tracking, here, *showing, others, problem
        elif problem == "NO LOCATION":
            what = screens.notice, here, problem, "SET IT AT", self.core.page_address if online else ""
        elif problem == "NO WIFI":
            what = screens.notice, here, problem, "TRYING AGAIN"
        elif problem:
            asked, wait = self._asked
            what = screens.no_data, here, max(0, math.ceil(asked + wait - time.monotonic())) if wait else None
        elif not self._answered:
            what = screens.notice, here, "WAITING", "SETTINGS PAGE", self.core.page_address, False
        else:
            last = next(iter(self._recent), None)
            at = f"{last['at'].astimezone():%H:%M}" if last and self.core.clock_ok() else ""
            what = screens.clear, here, last["name"] if last else "", at
        if what != self._drawn[0]:
            self._drawn = what, what[0](*what[1:])
        return self._drawn[1]

    def status(self, online):
        problem, last = self._problem(online), next(iter(self._recent), None)
        ago = int(time.time() - last["at"].timestamp()) if last else None
        showing = self._current()[0]
        if showing:
            ago = int(time.monotonic() - self._seen_at)
        return {"ok": problem is None, "error": problem[1] if problem else None,
                "lastPlane": last["name"] if last else None,
                "secondsAgo": max(0, ago) if ago is not None else None}
