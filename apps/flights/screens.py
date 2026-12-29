"""The scope, the close-up of one plane, and the quiet screen."""

import math

from pibase.draw import trouble
from pibase.ink import Pen, ease

from . import planes

MID = (160, 120)
RINGS = (10, 25, 40, 55)
PX = 2.35  # pixels per nautical mile on the scope
POINTS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")


def compass(degrees):
    return POINTS[round(degrees % 360 / 22.5) % 16]


def _away(degrees):
    """Unit step on the screen for a compass direction, north up."""
    a = math.radians(degrees)
    return math.sin(a), -math.cos(a)


def look(p, bearing, k=1.0, size=7):
    """The arrow at the screen's edge that lines up with the scale on the case."""
    dx, dy = _away(bearing)
    reach = min(160 / abs(dx) if abs(dx) > 1e-9 else 1e9, 120 / abs(dy) if abs(dy) > 1e-9 else 1e9)
    x, y = 160 + dx * reach, 120 + dy * reach
    nx, ny = (-math.copysign(1, dx), 0) if abs(abs(dx * reach) - 160) < .5 else (0, -math.copysign(1, dy))
    p.fill([(x - ny * size * .8, y - nx * size * .8), (x + ny * size * .8, y + nx * size * .8),
            (x + nx * size, y + ny * size)], k)


def glyph(p, x, y, heading, size=6, k=1.0, w=1.3):
    """A plane from above."""
    fx, fy = _away(heading)

    def at(forward, right):
        return x + (fx * forward - fy * right) * size, y + (fy * forward + fx * right) * size
    p.line([at(1.05, 0), at(-1, 0)], k, w)
    p.line([at(-.35, -1), at(.3, 0), at(-.35, 1)], k, w)
    p.line([at(-1.1, -.42), at(-.8, 0), at(-1.1, .42)], k, w)


def name_of(plane):
    return plane["callsign"] or plane["reg"] or plane["hex"] or "UNKNOWN"


# ---------- close-up ----------

def _altitude(p, plane, t):
    x, top, bottom = 254, 44, 170

    def y(feet):
        return bottom - (bottom - top) * max(0, min(45000, feet)) / 45000
    p.text(312, 40, "×1000 FT", 9.5, .45, anchor="r")
    p.line([(x, top - 4), (x, bottom + 4)], .45)
    feet = plane["altitude_ft"]
    for step in range(0, 46, 5):
        long = step % 10 == 0
        p.line([(x - (7 if long else 4), y(step * 1000)), (x, y(step * 1000))], .45)
        if long and step and (feet is None or abs(step * 1000 - feet) > 3500):
            p.text(x + 8, y(step * 1000) + 4, str(step), 11, .38, mono=True)
    e = ease((t - .9) / .6)
    if feet is None or e <= 0:
        return
    now = y(feet * e)
    climb = plane["climb"] or 0
    if abs(climb) > 300:
        way = math.copysign(1, climb)
        p.hatch(x + 1, min(now, now - 24 * way), 5, 24, .8, 4, 1.2, -t * 6 * way)
    p.flag(x + 2, now, f"{max(0, feet) * e / 1000:.1f}")


def _route(p, info, t):
    e = ease((t - .6) / 1.0)
    p.text(8, 211, info["from"]["code"], 30, 1.1, True, True)
    p.text(312, 211, info["to"]["code"], 30, 1.1, True, True, "r")
    left = 8 + p.width(info["from"]["code"], 30, True, True) + 9
    right = 312 - p.width(info["to"]["code"], 30, True, True) - 9
    y, done = 201, info["done"]
    p.line([(left, y), (right, y)], .4)
    for i in range(11):
        x = left + (right - left) * i / 10
        p.line([(x, y), (x, y + (5 if i % 5 else 8))], .4)
    middle = ""
    if done is not None:
        x = left + (right - left) * done * e
        p.hatch(left, y - 9, max(0, x - left), 8, .62)
        glyph(p, min(right - 7, max(left + 7, x)), y - 5, 90, 7.5, 1.1, 1.8)
        middle = f"{info['togo']:,} MI TO GO"
    room = (296 - p.width(middle, 11, True, True)) / 2 - 8
    p.text(8, 229, p.fit(info["from"]["city"].upper(), room, 11, track=.3), 11, .55, track=.3)
    p.text(312, 229, p.fit(info["to"]["city"].upper(), room, 11, track=.3), 11, .55, anchor="r", track=.3)
    p.text(160, 229, middle, 11, .9, True, True, "m")


def _no_route(p, plane, seen):
    heading = plane["heading"]
    if heading is not None:
        p.text(8, 211, compass(heading), 30, 1.1, True, True)
        p.text(8, 229, f"HEADING {round(heading) % 360:03d}", 11, .55, track=.3)
        p.circle(160, 201, 15, .4)
        for d in range(0, 360, 45):
            dx, dy = _away(d)
            end = 19 if d % 90 == 0 else 17
            p.line([(160 + dx * 15, 201 + dy * 15), (160 + dx * end, 201 + dy * end)], .5)
        glyph(p, 160, 201, heading, 9, 1.1, 1.8)
    p.text(160, 229, "ROUTE UNKNOWN", 11, .9, True, True, "m")
    p.text(312, 211, str(seen), 30, 1.1, True, True, "r")
    p.text(312, 229, "TIMES SEEN" if seen != 1 else "TIME SEEN", 11, .55, anchor="r", track=.3)


def contact(plane, info, t, clock="", warning=""):
    """One plane, up close. t is seconds since it was picked up."""
    p = Pen()
    name, shape, length, span, exact = planes.describe(plane["type"], plane["category"])
    m = planes.model(shape, length, span)
    cx, cy, yaw = 134, 101, 2.2 + t * .3
    p.line([(8, cy + 34), (236, cy + 34)], .13, .8, dash=(2, 5))
    p.line([(cx, 40), (cx, 170)], .13, .8, dash=(2, 5))
    at = planes.draw(p, m, cx, cy, 196, yaw, shown=ease(t / 1.6), spin=t * 9)

    title = p.fit(name_of(plane), 130, 21, True, True)
    x = 17 + p.text(8, 26, title, 21, 1.15, True, True)
    room = 312 - p.width(clock, 14, True, True) - 8 - x
    p.text(x, 18, p.fit((name or info["model"] or plane["type"] or "TYPE UNKNOWN").upper(), room, 11, track=.3), 11, .75, track=.3)
    who = info["airline"] or info["owner"] or ("MILITARY" if plane["military"] else "")
    p.text(x, 29, p.fit(who.upper(), room, 11, track=.3), 11, .45, track=.3)
    p.text(312, 20, clock, 14, .7, True, True, "r")
    _altitude(p, plane, t)

    if t > 1.5 and plane["speed_kt"]:
        nose = at(m.nose)
        reach = ease((t - 1.5) / .4)
        p.line([(8, 57), (8 + 54 * reach, 57)], .8)
        p.text(8, 53, f"{plane['speed_kt']} KT", 13, 1, True, True)
        if reach > .9:
            p.line([(62, 57), nose], .5, .9)
            p.dot(*nose, 2)
    if t > 1.8 and exact:
        tip = max(at(m.tip), at(m.tip * [1, -1, 1]), key=lambda q: q[1])
        label = f"{'ROTOR' if shape == 'heli' else 'SPAN'} {round(span * 3.28084)} FT"
        p.line([(240, 170), (160, 170)], .8)
        p.text(240, 166, label, 11, .85, True, True, "r")
        p.line([(160, 170), tip], .5, .9)
        p.dot(*tip, 2)
    if t > 1.2:
        p.text(8, 151, "LOOK", 9.5, .5, track=.6)
        p.text(8, 170, f"{plane['miles']:.1f} MI {compass(plane['bearing'])}", 16, 1, True, True)
    p.line([(8, 180), (312, 180)], .3)
    if warning:
        p.hatch(8, 187, 304, 6, 1, 10, 4, t * 10)
        p.text(160, 214, p.fit(warning.upper(), 300, 14, True, True), 14, 1.1, True, True, "m")
    elif info["from"]:
        _route(p, info, t)
    else:
        _no_route(p, plane, info["seen"])
    look(p, plane["bearing"], 1.1 if int(t * 2.5) % 2 == 0 or t < 1 else .45)
    return p.image()


# ---------- scope ----------

def _spot(bearing, nm):
    dx, dy = _away(bearing)
    return MID[0] + dx * nm * PX, MID[1] + dy * nm * PX


def _backdrop(p, t, fields):
    mx, my = MID
    sweep = t * 60 % 360
    for i in range(24):  # a fan that fades behind the leading line
        a, b = _away(sweep - i * 2.4), _away(sweep - (i + 1) * 2.4)
        p.fill([MID, (mx + a[0] * 210, my + a[1] * 210), (mx + b[0] * 210, my + b[1] * 210)], .17 * (1 - i / 24) ** 1.6)
    dx, dy = _away(sweep)
    p.line([MID, (mx + dx * 210, my + dy * 210)], .55)
    for nm in RINGS:
        p.circle(mx, my, nm * PX, .34 if nm < 50 else .22, .9)
    for d in range(0, 360, 30):
        dx, dy = _away(d)
        p.line([(mx + dx * r * PX, my + dy * r * PX) for r in (38.4, 41.6)], .5)
    for nm in (25, 40):
        x, y = _spot(135, nm)
        p.text(x + 2, y + 7, str(nm), 9.5, .4, mono=True)
    for code, bearing, nm in fields:
        x, y = _spot(bearing, nm)
        p.line([(x - 3, y), (x + 3, y)], .5)
        p.line([(x, y - 3), (x, y + 3)], .5)
        p.text(x + 5, y + 9, code, 9.5, .4, mono=True)
    p.line([(mx - 5, my + 4), (mx, my - 5), (mx + 5, my + 4)], 1, 1.4, True)
    return sweep


def scope(tracks, t, fields=(), locked=None, locked_for=0.0, clock="", warning=""):
    """Every plane nearby. tracks are placed by bearing and distance, moved along by their speed."""
    p = Pen()
    sweep = _backdrop(p, t, fields)
    # Label areas in use, so names don't print over each other.
    taken = [(x + 5, y + 1, 24, 10) for x, y in (_spot(bearing, nm) for _, bearing, nm in fields)]

    def free(x, y, w, h):
        if x + w > 320 or y < 24 or any(x < a + c and a < x + w and y < b + d and b < y + h for a, b, c, d in taken):
            return False
        taken.append((x, y, w, h))
        return True

    order = sorted(tracks, key=lambda c: (c["hex"] != locked, c["miles"]))
    for c in order:
        x, y = _spot(c["bearing"], c["miles"] / 1.15078)
        heading = c["heading"] or 0
        hx, hy = _away(heading)
        ahead = (c["speed_kt"] or 0) / 3600 * PX * min(c["age"], 30)
        x, y = x + hx * ahead, y + hy * ahead
        if not (-5 < x < 325 and -5 < y < 245):
            continue
        for i, (bearing, miles) in enumerate(reversed(c["trail"][-6:])):
            p.dot(*_spot(bearing, miles / 1.15078), 1, .5 * (1 - i / 7))
        behind = (sweep - math.degrees(math.atan2(x - MID[0], MID[1] - y))) % 360 / 360
        glow = .55 + .5 * max(0, 1 - behind * 2.5)
        if c["hex"] == locked and locked_for > 0:
            e = ease(locked_for / .7)
            half = 60 - 46 * e
            glyph(p, x, y, heading, 7.5, 1.15, 1.9)
            p.bracket(x - half, y - half, 2 * half, 2 * half, 1.1, 7, 1.5)
            taken.append((x - 14, y - 14, 28, 28))
            if e > .95:
                right, up = x < 226, y > 62
                side, rise = (1 if right else -1), (-1 if up else 1)
                lx, ly = x + 24 * side, y + 24 * rise
                p.line([(x + 14 * side, y + 14 * rise), (lx, ly), (lx + 66 * side, ly)], .9)
                left = lx + 3 if right else lx - 66
                p.text(left, ly - 4, p.fit(name_of(c), 66, 14, True, True), 14, 1.15, True, True)
                level = f"{round(c['altitude_ft'] / 100):03d}" if c["altitude_ft"] is not None else "---"
                p.text(left, ly + 13, f"{level} {c['type']}", 11, .8, mono=True)
                taken.append((left, ly - 16, 68, 32))
            look(p, c["bearing"], 1.1)
        else:
            glyph(p, x, y, heading, 6.5, glow, 1.4)
            text = name_of(c)
            w = p.width(text, 9.5, mono=True)
            if free(x + 9, y - 12, w, 11):
                p.text(x + 9, y - 3, text, 9.5, .6 * glow + .1, mono=True)
            elif x > w + 9 and free(x - 9 - w, y + 2, w, 11):
                p.text(x - 9 - w, y + 11, text, 9.5, .6 * glow + .1, mono=True)
            look(p, c["bearing"], .42, 4)
    p.box(0, 0, 92, 24, 0)
    p.box(262, 0, 58, 24, 0)
    p.box(0, 220, 78, 20, 0)
    p.text(8, 19, "SCOPE", 14, 1, True, True)
    p.text(56, 19, "40NM", 11, .55, mono=True)
    p.text(312, 19, clock, 14, .9, True, True, "r")
    p.text(8, 232, f"{len(tracks)} TRACK{'S' if len(tracks) != 1 else ''}", 11, .8, True, True)
    if warning:
        p.box(90, 218, 230, 22, 0)
        p.text(312, 232, p.fit(warning.upper(), 215, 11, True, True), 11, 1.1, True, True, "r")
    return p.image()


def quiet(t, fields, clock, note, last="", address=""):
    """Nothing to show: the time, why it's quiet, and the last plane."""
    p = Pen()
    _backdrop(p, t, fields)
    p.box(72, 82, 176, 78, 0)
    p.bracket(72, 82, 176, 78, .8, 9, 1.3)
    p.text(160, 124, clock or "--:--", 42, 1.1, True, True, "m")
    p.text(160, 147, note.upper(), 13, .8, True, True, "m", 1.2)
    p.box(0, 0, 92, 24, 0)
    p.text(8, 19, "SCOPE", 14, 1, True, True)
    p.text(56, 19, "40NM", 11, .55, mono=True)
    p.box(0, 216, 320, 24, 0)
    if last:
        p.text(8, 232, "LAST", 11, .5, mono=True)
        p.text(44, 232, p.fit(last, 268, 12, True, True), 12, .9, True, True)
    elif address:
        p.text(8, 232, "SETTINGS", 11, .5, mono=True)
        p.text(74, 232, address, 12, .9, True, True)
    return p.image()


def fault(t, fields, title, body, address=""):
    """Something is wrong, and this says what."""
    p = Pen()
    _backdrop(p, t, fields)
    trouble(p, title, body, t)
    p.box(0, 0, 80, 24, 0)
    p.text(8, 19, "SIGNAL", 14, 1, True, True)
    if address:
        p.box(0, 216, 320, 24, 0)
        p.text(8, 232, "SETTINGS", 11, .5, mono=True)
        p.text(74, 232, address, 12, .9, True, True)
    return p.image()
