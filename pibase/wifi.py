"""WiFi through NetworkManager: join, forget, and a setup hotspot when stuck.

How it behaves:
  connected            -> leave it alone
  no WiFi for a minute -> start our own hotspot so a phone can reach the settings page
  hotspot up           -> every 5 minutes, if nobody is using the page, try the saved
                          networks again (a router often boots slower than the Pi)

The Pi has one radio, so it can't scan while the hotspot is on. We scan just before
turning it on and show that list.
"""

import logging
import re
import secrets
import subprocess
import threading
import time

log = logging.getLogger("wifi")

HOTSPOT = "flightpi-setup"
HOTSPOT_ADDRESS = "10.42.0.1"


class WifiError(Exception):
    """Has a message that's fine to show on the page."""


def split_terse(line):
    """nmcli -t separates fields with ':' and writes a real ':' as '\\:'."""
    fields, field, escaped = [], "", False
    for char in line:
        if escaped:
            field, escaped = field + char, False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append(field)
            field = ""
        else:
            field += char
    return fields + [field]


def security_args(kind, password):
    """nmcli settings for a network's security, as nmcli reports it when scanning."""
    kind = kind.upper()
    if not kind or kind == "--":
        return []
    if "802.1X" in kind:
        raise WifiError("That network needs a username, which FlightPi can't do.")
    if "WPA" not in kind:
        raise WifiError("That network uses old security (WEP) that FlightPi doesn't support.")
    if not 8 <= len(password) <= 63:
        raise WifiError("WiFi passwords are 8 to 63 characters.")
    method = "wpa-psk" if re.search(r"WPA[12]?(?!\d)", kind) else "sae"  # sae = WPA3 only
    return ["wifi-sec.key-mgmt", method, "wifi-sec.psk", password]


class Wifi:
    HOTSPOT_AFTER = 60
    RETRY_EVERY = 300
    QUIET_FOR = 120

    def __init__(self, device="wlan0", now=time.monotonic):
        self.device = device
        self._now = now
        self._busy = threading.Lock()  # one change at a time
        self.state = "starting"        # starting, online, offline, joining, setup
        self.network = None
        self.signal = None
        self.address = None
        self.joining = None
        self.problem = ""              # why the last join failed
        self.hotspot_name = "FlightPi-Setup"
        self.hotspot_password = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
        self.last_used = -1e9          # last time someone opened the page
        self._complaint = ""
        self._networks = []
        self._scanned = -1e9
        self._down_since = now()
        self._detailed = -1e9          # last time we looked up signal and address
        self._hotspot_since = 0
        self._stop = threading.Event()

    # ---------- talking to nmcli ----------

    def _nm(self, *args, wait=15):
        """Run nmcli. Arguments can hold passwords, so they're never logged."""
        try:
            done = subprocess.run(["nmcli", "--wait", str(wait), *args],
                                  capture_output=True, text=True, timeout=wait + 15)
        except subprocess.TimeoutExpired:
            raise WifiError("WiFi took too long to answer.") from None
        except OSError:
            raise WifiError("NetworkManager isn't available on this Pi.") from None
        if done.returncode:
            raise WifiError((done.stderr or done.stdout).strip() or "WiFi command failed.")
        return done.stdout

    def _active(self):
        """(name, uuid, is it fully connected) for whatever the WiFi device is on."""
        out = self._nm("-g", "GENERAL.STATE,GENERAL.CONNECTION,GENERAL.CON-UUID",
                       "device", "show", self.device)
        state, name, uuid = (out.split("\n") + ["", "", ""])[:3]
        return split_terse(name)[0], uuid.strip(), state.startswith("100")

    def saved(self):
        """[(network name, uuid)], most recently used first, without our own hotspot."""
        found = []
        listing = self._nm("-t", "-f", "UUID,TYPE,TIMESTAMP,NAME", "connection", "show")
        for line in listing.splitlines():
            uuid, kind, used, name = (split_terse(line) + [""] * 4)[:4]
            if kind == "802-11-wireless" and name != HOTSPOT:
                found.append((int(used or 0), self._ssid(uuid), uuid))
        return [(ssid, uuid) for _, ssid, uuid in sorted(found, reverse=True)]

    def _ssid(self, uuid):
        out = self._nm("-g", "802-11-wireless.ssid", "connection", "show", "uuid", uuid)
        return split_terse(out.rstrip("\n"))[0]

    def scan(self, fresh=False):
        """Networks in range, strongest first. Cached while the hotspot is on."""
        too_soon = self._now() - self._scanned < (10 if fresh else 60)
        if self.state in ("setup", "joining") or (too_soon and self._networks):
            return self._networks
        out = self._nm("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                       "ifname", self.device, "--rescan", "yes" if fresh else "auto", wait=20)
        best = {}
        for line in out.splitlines():
            name, signal, kind = (split_terse(line) + ["", "", ""])[:3]
            if name and int(signal or 0) > best.get(name, {"signal": -1})["signal"]:
                kind = "" if kind == "--" else kind
                best[name] = {"name": name, "signal": int(signal or 0), "locked": bool(kind), "security": kind}
        self._networks = sorted(best.values(), key=lambda n: -n["signal"])
        self._scanned = self._now()
        return self._networks

    # ---------- changes ----------

    def join(self, name, password=""):
        """Switch networks. Goes back to what was working if it fails."""
        with self._busy:
            before, before_uuid, was_connected = self._active()
            self.joining, self.state, self.problem = name, "joining", ""
            log.info("joining a network")
            added = None
            try:
                known = [uuid for ssid, uuid in self.saved() if ssid == name]
                if known and not password:
                    self._nm("connection", "up", "uuid", known[0], wait=45)
                else:
                    kind = next((n["security"] for n in self._networks if n["name"] == name), "WPA2")
                    out = self._nm("connection", "add", "type", "wifi", "ifname", self.device,
                                   "con-name", name, "ssid", name, *security_args(kind, password))
                    added = re.search(r"\(([0-9a-f-]{36})\)", out).group(1)
                    self._nm("connection", "up", "uuid", added, wait=45)
                    for old in known:  # replaced by the one that just worked
                        self._nm("connection", "delete", "uuid", old)
                log.info("joined")
                self._refresh()
            except WifiError as error:
                self.problem = f"Couldn't join {name}. " + self._explain(str(error))
                log.warning("join failed: %s", self._explain(str(error)))
                if added:
                    self._try("connection", "delete", "uuid", added)
                if was_connected and before != HOTSPOT:
                    self._try("connection", "up", "uuid", before_uuid, wait=45)
                    self._refresh()
                else:
                    self._start_hotspot()
            finally:
                self.joining = None
                if self.state == "joining":  # neither worked: the watcher takes over
                    self.state, self._down_since = "offline", self._now()

    def join_later(self, name, password):
        """join() for a background thread, where nobody is there to catch an error."""
        def work():
            try:
                self.join(name, password)
            except Exception:
                log.exception("joining crashed")
        timer = threading.Timer(1, work)
        timer.daemon = True
        timer.start()

    def forget(self, name):
        if name == self.network:
            raise WifiError("FlightPi is using that network right now.")
        with self._busy:
            for ssid, uuid in self.saved():
                if ssid == name:
                    self._nm("connection", "delete", "uuid", uuid)

    @staticmethod
    def _explain(error):
        low = error.lower()
        if "secrets" in low or "password" in low or "802-1x" in low:
            return "Check the password."
        if "no network with ssid" in low or "not be found" in low or "ssid" in low:
            return "It's out of range."
        if "ip configuration" in low:
            return "It connected but didn't get an address."
        return "Try again closer to the router."

    def _try(self, *args, wait=15):
        try:
            self._nm(*args, wait=wait)
            return True
        except WifiError:
            return False

    def _start_hotspot(self):
        self._try("connection", "delete", "id", HOTSPOT)
        self._nm("connection", "add", "type", "wifi", "ifname", self.device, "con-name", HOTSPOT,
                 "autoconnect", "no", "ssid", self.hotspot_name,
                 "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg",
                 "ipv4.method", "shared", "ipv4.addresses", HOTSPOT_ADDRESS + "/24",
                 "ipv6.method", "disabled",
                 # Plain WPA2 with PMF off: what phones reliably accept from a Pi.
                 "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.proto", "rsn",
                 "wifi-sec.pairwise", "ccmp", "wifi-sec.group", "ccmp", "wifi-sec.pmf", "disable",
                 "wifi-sec.psk", self.hotspot_password)
        self._nm("connection", "up", "id", HOTSPOT, wait=30)
        self.state, self.network, self.signal = "setup", None, None
        self.address = HOTSPOT_ADDRESS
        self._hotspot_since = self._now()
        log.info("setup hotspot on")

    def _try_saved(self):
        """Look for any saved network in range and join it."""
        self._scanned = -1e9
        try:
            nearby = {n["name"] for n in self.scan(fresh=True)}
            known = self.saved()
        except WifiError:
            return False
        for ssid, uuid in known:
            if ssid in nearby and self._try("connection", "up", "uuid", uuid, wait=45):
                return True
        return False

    # ---------- keeping an eye on it ----------

    def _refresh(self):
        name, uuid, connected = self._active()
        if name == HOTSPOT:
            self.state = "setup"
            return
        if not connected:
            if self.state not in ("starting", "offline"):
                self.state, self._down_since = "offline", self._now()
                log.warning("WiFi lost")
            self.network = self.signal = self.address = None
            return
        if self.state == "online" and self._now() - self._detailed < 30:
            return
        if self.state != "online":
            log.info("WiFi connected")
        self.state, self._detailed = "online", self._now()
        self.network = self._ssid(uuid)
        address = self._nm("-g", "IP4.ADDRESS", "device", "show", self.device).split("|")[0].strip()
        self.address = address.split("/")[0] or None
        out = self._nm("-t", "-f", "IN-USE,SIGNAL", "device", "wifi", "list",
                       "ifname", self.device, "--rescan", "no")
        self.signal = next((int(x[1]) for x in map(split_terse, out.splitlines()) if x[0] == "*"), None)

    def tick(self):
        if not self._busy.acquire(blocking=False):
            return  # a join is running
        try:
            self._refresh()
            now = self._now()
            if self.state in ("starting", "offline") and now - self._down_since >= self.HOTSPOT_AFTER:
                if self._try_saved():
                    self._refresh()
                else:
                    self._start_hotspot()
            elif (self.state == "setup" and now - self._hotspot_since >= self.RETRY_EVERY
                  and now - self.last_used >= self.QUIET_FOR and self.saved()):
                log.info("trying saved networks again")
                self._try("connection", "down", "id", HOTSPOT)
                self.state = "offline"
                if self._try_saved():
                    self._refresh()
                else:
                    self._start_hotspot()
        except WifiError as error:
            if str(error) != self._complaint:  # say it once, not every 5 seconds
                log.warning("WiFi check failed: %s", error)
            self._complaint = str(error)
            if self.state == "starting" and self._now() - self._down_since >= self.HOTSPOT_AFTER:
                self.state = "offline"
        else:
            self._complaint = ""
        finally:
            self._busy.release()

    def run(self):
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("WiFi check crashed")
            self._stop.wait(5)

    def stop(self):
        self._stop.set()
