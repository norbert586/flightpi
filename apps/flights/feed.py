"""Finds the closest plane. Main source adsb.fi, with adsb.lol as a sparing backup.

adsb.fi allows one request a second. adsb.lol allows 500 a day without a key, so the
backup is asked at most every 3 minutes (480 a day).
"""

import email.utils
import logging
import math
import os
import random
import time

import requests

log = logging.getLogger("feed")

FI = os.environ.get("FLIGHTPI_FI", "https://opendata.adsb.fi/api")
LOL = os.environ.get("FLIGHTPI_LOL", "https://api.adsb.lol")
AGENT = {"User-Agent": "FlightPi/2.0 (+https://github.com/norbert586/flightpi)"}


class FeedError(Exception):
    def __init__(self, text, wait=None):
        super().__init__(text)
        self.wait = wait


def miles(lat1, lon1, lat2, lon2):
    a, b = math.radians(lat1), math.radians(lat2)
    h = (math.sin((b - a) / 2) ** 2
         + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 3958.8 * 2 * math.asin(min(1, math.sqrt(h)))


def bearing(lat1, lon1, lat2, lon2):
    """Compass direction from the first place to the second, 0 to 360."""
    a, b, d = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    return math.degrees(math.atan2(math.sin(d) * math.cos(b),
                                   math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d))) % 360


def _seconds(header):
    """Retry-After is either a number of seconds or a date."""
    try:
        return float(header)
    except (TypeError, ValueError):
        pass
    try:
        return email.utils.parsedate_to_datetime(header).timestamp() - time.time()
    except (TypeError, ValueError):
        return None


def fetch(url):
    """Planes from one source. Error text never includes the URL: it has your location."""
    try:
        r = requests.get(url, headers=AGENT, timeout=(5, 10))
    except requests.Timeout:
        raise FeedError("Flight data is slow to answer") from None
    except requests.RequestException:
        raise FeedError("Can't reach flight data") from None
    if r.status_code == 429:
        raise FeedError("Flight data limit reached (429)", _seconds(r.headers.get("Retry-After")) or 60)
    if r.status_code != 200:
        raise FeedError(f"Flight data isn't working ({r.status_code})")
    try:
        data = r.json()
        planes = data.get("ac", data.get("aircraft"))
    except (ValueError, AttributeError):
        planes = None
    if planes is None:
        raise FeedError("Flight data sent something unreadable")
    return [p for p in planes if isinstance(p, dict)]


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _text(plane, key):
    return str(plane.get(key) or "").strip().upper()


def nearby(planes, lat, lon, reach):
    """Flying planes with a recent position, closest first."""
    found = []
    for p in planes:
        plat, plon = _num(p.get("lat")), _num(p.get("lon"))
        if plat is None or plon is None or p.get("alt_baro") == "ground" or (_num(p.get("seen_pos")) or 0) > 60:
            continue
        away = miles(lat, lon, plat, plon)
        if away > reach:
            continue
        speed, climb = _num(p.get("gs")), _num(p.get("baro_rate"))
        found.append({
            "hex": _text(p, "hex").lstrip("~"), "callsign": _text(p, "flight"),
            "reg": _text(p, "r"), "type": _text(p, "t"),
            "category": _text(p, "category"), "military": bool((_num(p.get("dbFlags")) or 0) % 2),
            "altitude_ft": _num(p.get("alt_baro")), "speed_kt": round(speed) if speed else None,
            "climb": climb if climb is not None else _num(p.get("geom_rate")), "heading": _num(p.get("track")),
            "lat": plat, "lon": plon, "miles": away, "bearing": bearing(lat, lon, plat, plon),
        })
    return sorted(found, key=lambda x: x["miles"])


def pick(planes, showing):
    """Closest plane, but don't flip back and forth between two at similar distances."""
    if not planes:
        return None
    same = next((p for p in planes if showing and p["hex"] == showing["hex"]), None)
    if same and planes[0]["miles"] > same["miles"] * 0.8:
        return same
    return planes[0]


class Feed:
    EVERY = 10
    BACKUP_EVERY = 180

    def __init__(self, now=time.monotonic):
        self._now = now
        self._fails = 0
        self._backup_at = -1e9
        self.error = None

    def poll(self, lat, lon, radius_nm):
        """(planes or None if we couldn't find out, seconds until the next try)"""
        reach = radius_nm * 1.15078
        # Ask about a spot within a mile or so, not your exact one. Distances are worked out here.
        spot = round(lat, 2), round(lon, 2), min(250, math.ceil(radius_nm) + 1)
        try:
            planes = fetch("{}/v3/lat/{}/lon/{}/dist/{}".format(FI, *spot))
            if self.error:
                log.info("flight data is back")
            self._fails, self.error = 0, None
            return nearby(planes, lat, lon, reach), self.EVERY
        except FeedError as error:
            self._fails += 1
            if str(error) != self.error:
                log.warning("%s", error)
            self.error = str(error)
            # 15s, 30s, 1m, 2m, 4m, then every 5m. Longer if the service asks for it.
            wait = min(300, 15 * 2 ** min(self._fails - 1, 6)) * random.uniform(0.9, 1.1)
            wait = max(wait, min(error.wait or 0, 3600))
        if self._fails >= 2 and self._now() - self._backup_at >= self.BACKUP_EVERY:
            self._backup_at = self._now()
            try:
                planes = fetch("{}/v2/point/{}/{}/{}".format(LOL, *spot))
                self.error = None
                return nearby(planes, lat, lon, reach), max(self.BACKUP_EVERY, wait)
            except FeedError:
                pass
        return None, wait
