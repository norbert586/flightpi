"""Starts everything: the screen, the web page, the WiFi watcher and the app.

  python3 -m pibase                      on the Pi
  python3 -m pibase --fake-screen x.png  anywhere, saving the screen to a picture
  python3 -m pibase --check              make sure this version can start, then stop
"""

import argparse
import importlib
import logging
import logging.handlers
import os
import signal
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from . import __version__, draw, health, report, web
from .pin import Pin
from .screen import SIZE, FakeScreen, NoScreen, Screen
from .settings import Settings
from .sysd import notify
from .updates import Updates
from .wifi import HOTSPOT_ADDRESS, Wifi

log = logging.getLogger("base")


class Core:
    KEEP_AFTER = 120  # seconds of running well before an update is kept

    def __init__(self, args):
        self.state_dir = Path(args.state)
        self.log_file = self.state_dir / "flightpi.log"
        self.settings = Settings(self.state_dir / "settings.json")
        self.pin = Pin()
        self.wifi = Wifi()
        self.updates = Updates(args.root, self.state_dir, args.branch)
        self.notice = self.updates.take_notice()
        self.app = importlib.import_module(f"apps.{args.app}").App(self)
        self.port = args.port
        self._stop = threading.Event()
        self._app_failed = False
        self._light = None
        self._hot = False
        self._well_at = 0
        self._clock_ok, self._clock_asked = False, -1e9

    # ---------- used by the web page and the app ----------

    def clock_ok(self):
        """False until the Pi's clock has synced, when the time can't be trusted."""
        if not self._clock_ok and time.monotonic() - self._clock_asked > 30:
            self._clock_ok, self._clock_asked = health.clock_is_set(), time.monotonic()
        return self._clock_ok

    @property
    def page_address(self):
        host = self.wifi.address or HOTSPOT_ADDRESS
        return host if self.port == 80 else f"{host}:{self.port}"

    def restart_soon(self):
        """Stop cleanly in a moment; systemd starts us again."""
        threading.Timer(1.5, self._stop.set).start()

    def report(self):
        secrets = [self.wifi.hotspot_password, self.wifi.network, self.settings["lat"], self.settings["lon"]]
        secrets += [n["name"] for n in self.wifi.scan()]
        try:
            secrets += [name for name, _ in self.wifi.saved()]
        except Exception:
            pass
        app = {k: v for k, v in self.app.status(self.wifi.state == "online").items() if k != "lastPlane"}
        return report.build(self.updates.version(), self.wifi, app, self.log_file, secrets)

    # ---------- the screen ----------

    def is_night(self, now):
        start, end, clock = self.settings["night_start"], self.settings["night_end"], f"{now:%H:%M}"
        if start == end or not self.clock_ok():
            return False
        return start <= clock < end if start < end else clock >= start or clock < end

    def picture(self, now, uptime):
        """(picture, does someone need to read it now)"""
        code, w = self.pin.visible(), self.wifi
        if code:
            return draw.pin(code, self.page_address), True
        if w.state == "setup":
            return draw.setup(w.hotspot_name, w.hotspot_password, HOTSPOT_ADDRESS, w.problem), True
        if w.state == "joining":
            return draw.message("Joining WiFi", w.joining or ""), True
        if w.state == "starting":
            return draw.starting([("VERSION", __version__), ("SCREEN", "OK"), ("SETTINGS", "OK"),
                                  ("WIFI", "LOOKING")]), False
        if self.notice and uptime < 30:
            return draw.message("Update undone", self.notice, True), False
        try:
            picture = self.app.draw(now, w.state == "online")
            assert picture.size == SIZE
            self._app_failed = False
            return picture, False
        except Exception:
            if not self._app_failed:
                log.exception("the app couldn't draw its screen")
            self._app_failed = True
            return draw.message("App error", "Get the debug report at " + self.page_address, True), False

    def _watch(self, threads):
        """Every 10 seconds, check that each part still works and the chip isn't too hot."""
        while not self._stop.wait(10):
            well = all(t.is_alive() for t in threads) and self.app.alive() and self._page_answers()
            if well:
                self._well_at = time.monotonic()
            else:
                log.error("a part stopped responding")
            self._hot = (health.snapshot(self.state_dir)["tempC"] or 0) >= 75

    def run(self, screen):
        signal.signal(signal.SIGTERM, lambda *_: self._stop.set())
        signal.signal(signal.SIGINT, lambda *_: self._stop.set())
        server = web.serve(self, self.port)
        threads = [threading.Thread(target=server.run, name="web", daemon=True),
                   threading.Thread(target=self.wifi.run, name="wifi", daemon=True)]
        for thread in threads:
            thread.start()
        self.app.start()
        self._well_at = began = time.monotonic()
        threading.Thread(target=self._watch, args=(threads,), name="watch", daemon=True).start()
        log.info("started, version %s", self.updates.version())
        notify("READY=1")

        last, confirmed, pinged = None, False, began
        while not self._stop.is_set():
            started = time.monotonic()
            now, uptime = datetime.now(), started - began
            picture, awake = self.picture(now, uptime)
            if picture is not last:  # only touch the screen when something changed
                if last is None or picture.tobytes() != last.tobytes():
                    screen.show(picture)
                last = picture
            night = self.is_night(now) and not awake
            light = self.settings["brightness"]
            if night:
                light = min(light, self.settings["night_brightness"])
            if light != self._light:
                screen.light(light)
                self._light = light
            # Ping systemd only while every part works, so a stuck part gets restarted.
            if started - pinged >= 10 and started - self._well_at < 40:
                pinged = started
                notify("WATCHDOG=1")
                if not confirmed and uptime >= self.KEEP_AFTER and not self._app_failed:
                    self.updates.confirm()
                    confirmed = True
            fps = 1 if night or self._hot else self.app.fps
            self._stop.wait(max(.01, 1 / fps - (time.monotonic() - started)))

        log.info("stopping")
        notify("STOPPING=1")
        self.app.stop()
        self.wifi.stop()
        try:
            screen.show(draw.message("Restarting", "Back in a minute"))
        finally:
            screen.close()

    def _page_answers(self):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/style.css", timeout=5) as r:
                return r.status == 200
        except OSError:
            return False


def check(args):
    """Everything short of touching the hardware: load it all and draw every screen."""
    with tempfile.TemporaryDirectory() as folder:
        args.state = folder
        core = Core(args)
        web.make_app(core)
        draw.pin("1234", "10.0.0.1")
        draw.setup("Name", "password", HOTSPOT_ADDRESS, "Note")
        draw.message("Title", "Some text")
        assert core.app.draw(datetime.now(), True).size == SIZE
        core.app.stop()
    print("ok")


def main():
    env = os.environ.get
    p = argparse.ArgumentParser(prog="pibase")
    p.add_argument("--app", default=env("FLIGHTPI_APP", "flights"))
    p.add_argument("--state", default=env("FLIGHTPI_STATE", "/var/lib/flightpi"))
    p.add_argument("--root", default=env("FLIGHTPI_ROOT", "/opt/flightpi"))
    p.add_argument("--branch", default=env("FLIGHTPI_BRANCH", "main"))
    p.add_argument("--port", type=int, default=int(env("FLIGHTPI_PORT", "80")))
    p.add_argument("--fake-screen", metavar="PNG")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.check:
        logging.basicConfig(level=logging.ERROR)
        return check(args)

    Path(args.state).mkdir(parents=True, exist_ok=True)
    keep = logging.handlers.RotatingFileHandler(Path(args.state) / "flightpi.log", maxBytes=300_000, backupCount=1)
    logging.basicConfig(level=logging.INFO, handlers=[keep, logging.StreamHandler()],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("waitress", "urllib3", "PIL"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    core = Core(args)
    if args.fake_screen:
        screen = FakeScreen(args.fake_screen)
    else:
        try:
            screen = Screen()
        except Exception:
            log.exception("couldn't open the screen")
            core.notice = core.notice or "The screen isn't responding. Restart the Pi, then check its wires."
            screen = NoScreen()
    core.run(screen)


if __name__ == "__main__":
    sys.exit(main())
