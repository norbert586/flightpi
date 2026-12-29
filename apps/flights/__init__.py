"""FlightPi: a scope of the sky around you, then a close look at the nearest plane.

This is the part you replace for a new project. The base calls:
  start(), stop()          run and stop any background work
  draw(now, online)        return a 320x240 picture; called `fps` times a second, so no waiting here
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


def fields_near(lat, lon, most=4):
    """Airports to mark on the scope, big ones first, spaced apart."""
    found = []
    for code, alat, alon, big in json.loads((Path(__file__).parent / "airports.json").read_text()):
        if abs(alat - lat) < 1.2 and abs(alon - lon) < 2.5:
            nm = miles(lat, lon, alat, alon) / 1.15078
            if 5 < nm < 34:
                found.append((not big, nm, code, bearing(lat, lon, alat, alon)))
    kept = []
    for _, nm, code, way in sorted(found):
        x, y = screens._spot(way, nm)
        if all(abs(x - a) > 26 or abs(y - b) > 14 for a, b, _ in kept):
            kept.append((x, y, (code, way, nm)))
    return [f for _, _, f in kept[:most]]


class App:
    fps = 8
    SCOPE_FOR = 6      # seconds on the scope when a new plane is picked
    CLOSE_FOR = 45     # then this long up close, before another look at the scope
    FORGET_AFTER = 90  # seconds a plane stays up once data stops
    WATCHED = ("altitude_ft", "speed_kt", "heading", "miles", "bearing")

    def __init__(self, core):
        self.core = core
        self.feed = Feed()
        self.lookup = Lookup()
        self.history = History(core.state_dir / "history.db")
        self._recent = self.history.recent()
        self._lock = threading.Lock()
        self._showing = None       # (plane, details, when it was picked)
        self._tracks = []
        self._trails = {}
        self._fields = []
        self._seen_at = -1e9       # when data last arrived
        self._asked = (0, None)    # when we last asked, and the wait until the next time
        self._changed = ()         # which values are new for the plane on screen
        self._answered = False     # have we heard from the feed since starting
        self._beat = self._born = time.monotonic()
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
        place = None
        while not self._stop.is_set():
            wait = 2
            try:
                settings = self.core.settings
                here = (settings["lat"], settings["lon"], settings["radius_nm"])
                if here != place:
                    place = here
                    fields = fields_near(here[0], here[1]) if None not in here else []
                    with self._lock:
                        self._showing, self._tracks, self._trails, self._fields = None, [], {}, fields
                if None not in here and self.core.wifi.state == "online":
                    wait = self._update(*here)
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
                if (s["lat"], s["lon"], s["radius_nm"]) != place:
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
        trails = {p["hex"]: (self._trails.get(p["hex"], []) + [(p["bearing"], p["miles"])])[-7:] for p in planes}
        info = None
        if plane:
            info = self.lookup.details(plane)
            if self.history.add(plane, info):
                self._recent = self.history.recent()
            info["seen"] = max(1, self.history.visits(plane["hex"]))
        with self._lock:
            self._trails, self._tracks, self._seen_at = trails, planes[:30], now
            if plane is None:
                self._showing = None
            else:
                same = before and before["hex"] == plane["hex"] and self._showing
                self._changed = {k for k in self.WATCHED if same and self._shown(before, k) != self._shown(plane, k)}
                self._showing = (plane, info, self._showing[2] if same else time.monotonic())
        return wait

    @staticmethod
    def _shown(plane, key):
        """A value as precisely as the screen shows it."""
        value = plane[key]
        if key == "bearing":
            return screens.compass(value)
        return round(value, 1 if key == "miles" else None) if value is not None else None

    # ---------- for the base ----------

    def _current(self):
        with self._lock:
            age = time.monotonic() - self._seen_at
            if age > (200 if self.feed.error is None else self.FORGET_AFTER):  # the backup answers every 3 minutes
                self._showing, self._tracks = None, []
            tracks = [{**p, "age": age, "trail": self._trails.get(p["hex"], [])} for p in self._tracks]
            return self._showing, tracks, self._fields

    def _problem(self, online):
        if self.core.settings["lat"] is None or self.core.settings["lon"] is None:
            return "NO LOCATION", "Set your location on the settings page"
        if not online:
            return "NO WIFI", "WiFi lost. Trying again"
        if self.feed.error:
            return "NO FLIGHT DATA", self.feed.error
        return None

    def draw(self, now, online):
        showing, tracks, fields = self._current()
        problem = self._problem(online)
        at = time.monotonic()
        t, (asked, wait) = at - self._born, self._asked
        panel = {"clock": f"{now:%H:%M:%S}" if self.core.clock_ok() else "", "rx": at - self._seen_at,
                 "next": min(.999, (at - asked) / wait) if wait else None,
                 "net": online, "data": not self.feed.error, "changed": self._changed}
        if not showing:
            if problem:
                checks = [("WIFI", "OK" if online else "LOST"),
                          ("LOCATION", "NOT SET" if problem[0] == "NO LOCATION" else "OK"),
                          ("FLIGHT DATA", "FAILED" if self.feed.error else "WAITING")]
                if online and self.feed.error and wait:
                    checks.append(("TRY AGAIN IN", f"{max(0, math.ceil(asked + wait - at))} S"))
                return screens.fault(t, panel, *problem, checks, self.core.page_address if online else "")
            recent = [(r["name"], f"{r['at'].astimezone():%H:%M}" if panel["clock"] else "") for r in self._recent]
            note = "SKY CLEAR, LISTENING" if self._answered else "WAITING FOR FLIGHT DATA"
            return screens.quiet(t, panel, note, recent, "" if self._answered else self.core.page_address)
        plane, info, since = showing
        warning = problem[1] if problem else ""
        turn = (at - since) % (self.SCOPE_FOR + self.CLOSE_FOR)
        if turn < self.SCOPE_FOR:
            return screens.scope(tracks, t, fields, panel, plane["hex"], turn, warning)
        others = [p for p in tracks if p["hex"] != plane["hex"]]
        return screens.contact(plane, info, turn - self.SCOPE_FOR, panel, others, warning)

    def status(self, online):
        problem, last = self._problem(online), next(iter(self._recent), None)
        ago = int(time.time() - last["at"].timestamp()) if last else None
        showing, _, _ = self._current()
        if showing:
            ago = int(time.monotonic() - self._seen_at)
        return {"ok": problem is None, "error": problem[1] if problem else None,
                "lastPlane": last["name"] if last else None,
                "secondsAgo": max(0, ago) if ago is not None else None}
