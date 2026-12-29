"""Route, model and airline for one plane. Every part is allowed to be missing."""

import logging
import os
import time
from collections import OrderedDict

import requests

from .feed import AGENT, miles

log = logging.getLogger("lookup")

ADSBDB = os.environ.get("FLIGHTPI_ADSBDB", "https://api.adsbdb.com/v0")


class Cache:
    """Remembers answers, including "nothing found", for a while."""

    def __init__(self, size, hours):
        self._size, self._keep, self._items = size, hours * 3600, OrderedDict()

    def get(self, key, find):
        item = self._items.get(key)
        if item and time.monotonic() - item[0] < self._keep:
            self._items.move_to_end(key)
            return item[1]
        value = find(key)  # raises on a network problem, which isn't remembered
        self._items[key] = (time.monotonic(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._size:
            self._items.popitem(last=False)
        return value


def _json(url):
    r = requests.get(url, headers=AGENT, timeout=(5, 8))
    if r.status_code in (400, 404):
        return {}
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, dict) else {}


def _dig(data, *keys):
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _plane(code):
    a = _dig(_json(f"{ADSBDB}/aircraft/{code}"), "response", "aircraft") or {}
    maker, model = str(a.get("manufacturer") or ""), str(a.get("type") or "")
    if maker and not model.lower().startswith(maker.lower()):
        model = f"{maker} {model}".strip()
    return {"model": model, "owner": a.get("registered_owner") or ""}


def _airport(route, end):
    place = _dig(route, end) or {}
    return {"code": place.get("iata_code") or place.get("icao_code") or "",
            "city": place.get("municipality") or place.get("name") or "",
            "lat": place.get("latitude"), "lon": place.get("longitude")}


def _route(callsign):
    route = _dig(_json(f"{ADSBDB}/callsign/{callsign}"), "response", "flightroute") or {}
    start, end = _airport(route, "origin"), _airport(route, "destination")
    return {"airline": _dig(route, "airline", "name") or "",
            "from": start if start["code"] and end["code"] else None,
            "to": end if start["code"] and end["code"] else None}


def progress(plane, start, end):
    """(share of the trip flown, miles to go), or None if this can't be the right route.

    Routes come from a list of flight numbers, which can be out of date. If the plane is
    far off the line between the two airports, the route is wrong and shouldn't be shown.
    """
    places = (start["lat"], start["lon"], end["lat"], end["lon"])
    if not all(isinstance(v, (int, float)) for v in places):
        return None, None
    flown = miles(start["lat"], start["lon"], plane["lat"], plane["lon"])
    left = miles(plane["lat"], plane["lon"], end["lat"], end["lon"])
    direct = miles(*places)
    if flown + left > direct * 1.25 + 100:
        raise ValueError("off route")
    return flown / max(flown + left, 1), round(left)


class Lookup:
    def __init__(self):
        self._planes, self._routes = Cache(300, 168), Cache(300, 2)

    def details(self, plane):
        found = {"model": "", "owner": "", "airline": "", "from": None, "to": None, "done": None, "togo": None}
        for cache, key, find in ((self._planes, plane["hex"], _plane), (self._routes, plane["callsign"], _route)):
            if not key.isalnum():
                continue
            try:
                found.update(cache.get(key, find))
            except (requests.RequestException, ValueError, AttributeError, TypeError) as error:
                log.info("lookup skipped: %s", type(error).__name__)
        if found["from"]:
            try:
                found["done"], found["togo"] = progress(plane, found["from"], found["to"])
            except ValueError:
                found["from"] = found["to"] = None
        return found
