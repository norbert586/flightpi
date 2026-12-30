"""One instrument panel: who the closest plane is, a small radar map, and three live values.

Nothing here moves by itself. The picture only changes when the flight data does, apart
from the countdown to the next try when data has stopped.
"""

import json
import math
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from pibase.draw import aside
from pibase.ink import ENGRAVED, INFO, LIVE, NAME, QUIET, TRACKED, TROUBLE, Pen, clean, fit, width

from . import planes

MIDDLE, RADIUS, ROSE = (99.5, 142.5), 72, 87  # the map, and the ring of ticks around it
REACH = 40                                    # miles from the middle to the edge of the map
MILE = RADIUS / REACH                         # pixels
MAKERS = {"AIRBUS", "BOEING", "BOMBARDIER", "CANADAIR", "CESSNA", "CIRRUS", "DASSAULT", "DIAMOND", "EMBRAER",
          "GULFSTREAM", "LEARJET", "LEONARDO", "LOCKHEED", "PILATUS", "PIPER", "RAYTHEON", "ROBINSON"}
OTHER = "#E6E8E6"                             # planes that aren't being followed
WATER, SHORE, RIVER, SMALL_ROAD, ROAD = "#0D2433", "#33708F", "#2C617C", "#19222C", "#54472B"


def name_of(plane):
    return plane["callsign"] or plane["reg"] or plane["hex"] or "UNKNOWN"


def _toward(degrees, far, start=MIDDLE):
    """The point this many pixels away in a compass direction, north up."""
    a = math.radians(degrees)
    return start[0] + math.sin(a) * far, start[1] - math.cos(a) * far


# ---------- the parts that never change ----------

def _load():
    return json.loads((Path(__file__).parent / "map.json").read_text())


def _edges(lines):
    """The box the map data was cut out of: west, south, east, north."""
    points = [p for group in lines.values() for line in group for p in line]
    return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points))


def covered(lat, lon):
    """True if we have map lines for this place."""
    west, south, east, north = _edges(_load())
    return west < lon < east and south < lat < north


def _map(p, lat, lon):
    lines = _load()
    west, south, east, north = _edges(lines)
    down = 69.094 * MILE
    across = down * math.cos(math.radians(lat))

    def place(line):
        return [(MIDDLE[0] + (x - lon) * across, MIDDLE[1] - (y - lat) * down) for x, y in line]

    def cut(a, b):  # an edge made by cutting the map out, which isn't a real shore
        return a[0] == b[0] in (west, east) or a[1] == b[1] in (south, north)

    p.c.save()
    p.c.arc(*MIDDLE, RADIUS, 0, 2 * math.pi)
    p.c.clip()
    p.fill([place(w) for w in lines["water"]], WATER)
    for water in lines["water"]:
        shore = [[water[0]]]
        for a, b in pairwise(water):
            if cut(a, b):
                shore.append([b])
            else:
                shore[-1].append(b)
        p.lines([place(s) for s in shore if len(s) > 1], SHORE, .8)
    for kind, color, w in (("riv", RIVER, .8), ("minor", SMALL_ROAD, .6), ("major", ROAD, .9)):
        p.lines([place(line) for line in lines[kind]], color, w)
    p.c.restore()


@lru_cache(maxsize=2)
def _blank(lat, lon, airports):
    """The empty panel with the map for one place. Drawn once, then kept."""
    p = Pen()
    p.window(8, 8, 304, 38)
    p.window(8, 54, 183, 178)
    if lat is not None and lon is not None:
        _map(p, lat, lon)
    p.circle(*MIDDLE, RADIUS, "#5D6E7F", .8)
    p.circle(*MIDDLE, RADIUS / 2, "#3B4957", .8, (1.5, 3))
    ticks = [d for d in range(0, 360, 5) if min(d % 90, 90 - d % 90) > 5]  # leaves room for the letters
    p.lines([[_toward(d, ROSE), _toward(d, ROSE - (10 if d % 30 == 0 else 6 if d % 10 == 0 else 4))] for d in ticks],
            "#A3AFBA", .8)
    for d, letter in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
        x, y = _toward(d, ROSE - 5.5)
        p.text(x, y + 3.85, letter, 11, "#F0F1EE", "title", "middle")
    for code, bearing, miles in airports:
        x, y = _toward(bearing, miles * MILE)
        p.lines([[(x - 2, y), (x + 2, y)], [(x, y - 2), (x, y + 2)]], QUIET, .8)
        p.text(x + 4, y + 7, code, 9, QUIET, "label")
    x, y = MIDDLE
    p.lines([[(x - 4, y), (x + 4, y)], [(x, y - 4), (x, y + 4)]], NAME, .9)
    p.text(184, 227, f"{REACH} MI", 9.5, QUIET, "label", "end", .2)
    for y, title in ((58, "ALTITUDE"), (120, "DISTANCE"), (182, "SPEED")):
        p.engrave(201, 312, y, title)
        p.window(201, y + 12, 111, 38)
    return p


# ---------- planes on the map ----------

def _plane(p, plane, color, size, ahead):
    """An arrowhead with a short line showing where it's going. A diamond if it doesn't say."""
    x, y = spot(plane)
    way = plane["heading"]
    if way is None:
        p.fill([[(x, y - 3.5), (x + 3.5, y), (x, y + 3.5), (x - 3.5, y)]], color)
        return
    p.lines([[_toward(way, 5 * size, (x, y)), _toward(way, 5 * size + ahead, (x, y))]], color, .7)
    a = math.radians(way)
    fx, fy = math.sin(a) * size, -math.cos(a) * size
    p.fill([[(x + fx * f - fy * r, y + fy * f + fx * r) for f, r in ((5.2, 0), (-4.2, 3.5), (-2, 0), (-4.2, -3.5))]], color)


def spot(plane):
    """Where a plane goes on the map. One that's farther than the map reaches sits on its edge."""
    return _toward(plane["bearing"], min(plane["miles"], REACH) * MILE)


def _sky(p, plane, others, live):
    for other in others:
        if other["miles"] * MILE <= RADIUS - 4:
            _plane(p, other, OTHER if live else QUIET, .85, 7)
    color = TRACKED if live else QUIET
    _plane(p, plane, color, 1.15, 14)
    x, y = (round(v) + .5 for v in spot(plane))
    p.lines([[(x + sx * 9, y + sy * 5.5), (x + sx * 9, y + sy * 9), (x + sx * 5.5, y + sy * 9)]
             for sx in (-1, 1) for sy in (-1, 1)], color)


# ---------- words and numbers ----------

def _model(plane, info, room):
    """What kind of plane it is. Without the maker, then with fewer words, if it doesn't fit."""
    words = clean(planes.describe(plane["type"])[0] or info["model"] or plane["type"] or "TYPE UNKNOWN").upper().split()

    def fits():
        return width(" ".join(words), 11, "label", .2) <= room
    if not fits() and len(words) > 1 and words[0] in MAKERS:
        words = words[1:]
    while not fits() and len(words) > 1:
        words = words[:-1]
    return fit(" ".join(words), room, 11, "label", .2)


def _route(p, start, end, done):
    a = 156 + p.text(156, 25.5, start, 16, INFO, spacing=.4)
    b = 303 - p.text(303, 25.5, end, 16, INFO, align="end", spacing=.4)
    a, b = round(a) + 6, round(b) - 7
    if done is None:
        p.box(a, 20, b - a, 1, "#3A4856")
    else:
        here = a + round((b - a) * done)
        p.box(a, 20, here - a, 1, INFO)
        p.box(here, 20, b - here, 1, "#3A4856")
        p.box(min(here, b - 2), 17, 2, 7, TRACKED)
    p.box(a, 18, 1, 5, INFO)
    p.box(b - 1, 18, 1, 5, "#6B7A89")


def _value(p, y, value, unit, live):
    p.text(287, y, "--" if value is None else value, 28, LIVE if live and value is not None else QUIET,
           align="end", spacing=.2)
    p.text(305, y, unit, 11, QUIET, "label", "end")


# ---------- the three states ----------

def tracking(here, plane, info, others=(), problem=""):
    """The closest plane. If there's a problem, everything that was live turns grey and amber says why."""
    p, live = Pen(_blank(*here)), not problem
    p.shrink(17, 38.5, name_of(plane), 34, NAME, 122, .4)
    p.box(146, 14, 1, 26, "#222C37")

    if info["from"] and info["to"]:
        _route(p, info["from"]["code"], info["to"]["code"], info["done"])
        note = "" if info["togo"] is None else f"{info['togo']:,} MI TO GO"
    else:
        who = info["airline"] or info["owner"] or ("MILITARY" if plane["military"] else "")
        p.text(156, 24.5, (who or "ROUTE NOT LISTED").upper(), 11, ENGRAVED if who else QUIET, "label", spacing=.2, room=147)
        note = ""
    used = p.text(303, 40, problem or note, 11, TROUBLE if problem else QUIET, "label", "end", .2)
    p.text(156, 40, _model(plane, info, 139 - used), 11, QUIET, "label", spacing=.2)

    _sky(p, plane, others, live)
    feet, knots = plane["altitude_ft"], plane["speed_kt"]
    _value(p, 99, None if feet is None else f"{max(0, round(feet / 25) * 25):,}", "FT", live)
    _value(p, 161, f"{plane['miles']:.1f}", "MI", live)
    _value(p, 223, None if knots is None else f"{knots}", "KT", live)
    return p.image()


def clear(here, name="", at=""):
    """No planes nearby: the last one seen, and when."""
    p = Pen(_blank(*here))
    p.shrink(17, 38.5, "CLEAR", 34, NAME, 122, .4)
    aside(p, "LAST SEEN", name or "NONE YET")
    p.text(303, 40, at, 15, INFO, align="end", spacing=.3)
    return p.image()


def notice(here, title, small, value="", trouble=True):
    """Something is wrong, or we're still waiting for the first data."""
    p = Pen(_blank(*here))
    p.shrink(17, 38.5, title, 34, TROUBLE if trouble else NAME, 122, .4)
    aside(p, small, value)
    return p.image()


def no_data(here, wait):
    """Flight data stopped. wait: seconds until the next try, or None."""
    p = Pen(_blank(*here))
    p.shrink(17, 38.5, "NO DATA", 34, TROUBLE, 122, .4)
    aside(p, "WIFI OK")
    if wait is not None:
        p.text(156, 40, "RETRY IN", 11, QUIET, "label", spacing=.2)
        p.text(303, 40, f"{wait} S" if wait < 100 else f"{math.ceil(wait / 60)} MIN", 15, INFO, align="end", spacing=.3)
    return p.image()
