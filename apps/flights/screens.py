"""The scope, the close-up of one plane, the quiet screen and the trouble screen.

Every moving part shows something real:
  RX light        flashes when flight data arrives
  tick on the ring  steps around once between two data requests
  arrows          run along the route flown so far, or up/down beside the altitude
  value in a bar  just changed
  wing lights     are the plane's own: two steady, one flashing
"""

import math

from pibase.draw import header, prompt, trouble
from pibase.ink import COLS, DIM, FULL, MID, H, W, Pen, clean, fit, on, step

from . import planes

CENTER, PX = (102, 120), 2.4   # the scope: middle, and pixels per nautical mile
RINGS = (10, 25, 40)
LIST = 26                      # the column where the list beside the scope starts
POINTS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")


def compass(degrees, points=16):
    return POINTS[round(degrees % 360 / (360 / points)) % points * (16 // points)]


def name_of(plane):
    return plane["callsign"] or plane["reg"] or plane["hex"] or "UNKNOWN"


def _away(degrees):
    """Unit step on the screen for a compass direction, north up."""
    a = math.radians(degrees)
    return math.sin(a), -math.cos(a)


def look(p, bearing, k=FULL):
    """The light at the screen's edge that lines up with the scale on the case."""
    dx, dy = _away(bearing)
    reach = min(160 / abs(dx) if abs(dx) > 1e-9 else 1e9, 120 / abs(dy) if abs(dy) > 1e-9 else 1e9)
    x, y = 160 + dx * reach, 120 + dy * reach
    if abs(abs(dx * reach) - 160) < .5:  # left or right side
        x, y, w, h = 0 if dx < 0 else W - 3, min(H - 16, max(0, y - 8)), 3, 16
    else:
        x, y, w, h = min(W - 16, max(0, x - 8)), 0 if dy < 0 else H - 3, 16, 3
    p.box(round(x) - 1, round(y) - 1, w + 2, h + 2, 0)
    p.box(round(x), round(y), w, h, k)


def glyph(p, x, y, heading, size=6, k=1.0, w=1.3):
    """A plane from above."""
    fx, fy = _away(heading)

    def at(forward, right):
        return x + (fx * forward - fy * right) * size, y + (fy * forward + fx * right) * size
    p.line([at(1.05, 0), at(-1, 0)], k, w)
    p.line([at(-.35, -1), at(.3, 0), at(-.35, 1)], k, w)
    p.line([at(-1.1, -.42), at(-.8, 0), at(-1.1, .42)], k, w)


def _top(p, title, t, panel):
    """panel: clock, rx (seconds since data arrived), net, data."""
    header(p, title, panel["clock"], (
        ("RX", panel["rx"] < .35),
        ("NET", panel["net"] or on(t, 1, .5)),
        ("DATA", panel["data"] or on(t, 1, .5))))


# ---------- close-up ----------

def _facts(plane, info, others):
    """Things worth a line at the bottom, one after another."""
    out = [f"LOCKED {name_of(plane)}, {plane['miles']:.0f} MI {compass(plane['bearing'])}"]
    if info["togo"] is not None and info["to"]:
        out.append(f"{info['togo']:,} MI TO {info['to']['city'].upper() or info['to']['code']}")
    out.append("FIRST TIME SEEN" if info["seen"] == 1 else f"SEEN {info['seen']} TIMES")
    if others:
        out.append(f"NEXT CLOSEST {name_of(others[0])}, {others[0]['miles']:.0f} MI {compass(others[0]['bearing'])}")
    return out


def _table(p, plane, span, t, panel):
    changed = panel["changed"] if panel["rx"] < .7 else ()
    feet, climb = plane["altitude_ft"], plane["climb"] or 0
    rows = [
        ("ALT", "altitude_ft", "--" if feet is None else "GROUND" if feet <= 0 else f"{round(feet / 25) * 25:,} FT"),
        ("SPEED", "speed_kt", f"{plane['speed_kt']} KT" if plane["speed_kt"] else "--"),
        ("HEAD", "heading", "--" if plane["heading"] is None else f"{round(plane['heading']) % 360:03d} {compass(plane['heading'], 8)}"),
        ("DIST", "miles", f"{plane['miles']:.1f} MI"),
        ("LOOK", "bearing", compass(plane["bearing"])),
        ("SPAN", "", f"{round(span * 3.28084)} FT" if span else "--"),
    ]
    for i, (label, key, value) in enumerate(rows):
        if t > .35 + .12 * i:  # printed a line at a time
            p.entry(23, 3.9 + i, 16, label, value, flip=key in changed)
    if abs(climb) > 300 and t > 1:  # three small arrows, running the way the plane is going
        up = climb > 0
        for i in range(3):
            lit = step(t, 4) % 4 == (2 - i if up else i)
            y = 64 + i * 4
            p.line([(219, y + (4 if up else 0)), (222, y + (0 if up else 4)), (225, y + (4 if up else 0))], FULL if lit else .3)


def _drawing(p, plane, shape, length, span, t):
    """The plane, plotted once from nose to tail, then left alone. Only its lights flash."""
    m = planes.model(shape, length, span)
    p.bracket(4.5, 60.5, 174, 100, DIM, 7)
    done = min(1, step(t, 8) / 8)
    if done <= 0:
        return
    at = planes.draw(p, m, 91, 113, 160, 2.45, shown=done)
    if done == 1:
        left, right = at(m.tip), at(m.tip * [1, -1, 1])
        p.dot(*left, 1.6, .9)
        p.dot(*right, 1.6, .9)
        if t % 1.4 < .12 or .25 < t % 1.4 < .37:  # the double flash of a real strobe
            for x, y in (left, right):
                p.line([(x - 5, y), (x + 5, y)], FULL)
                p.line([(x, y - 5), (x, y + 5)], FULL)
                p.dot(x, y, 2.6, 1.6)


def _route(p, info, t):
    a, b, y = info["from"], info["to"], 181
    p.put(0, 10.65, a["code"], face="big")
    p.put(-1, 10.65, b["code"], face="big")
    left, right = 2 * len(a["code"]) * 8 + 14, W - 2 * len(b["code"]) * 8 - 14
    done, wide = info["done"], right - left
    if done is None:
        p.line([(left, y + .5), (right, y + .5)], DIM, 1, dash=(2, 6))
    else:
        here = left + max(8, min(wide - 8, round(wide * done)))
        p.box(left, y, here - left - 9, 1, .5)
        p.line([(here + 10, y + .5), (right, y + .5)], DIM, 1, dash=(2, 6))
        # Arrows flowing toward the plane, one small step at a time.
        shift, gap = step(t, 5) % 6 * 4, 24
        for x in range(left - gap + shift, here - 12, gap):
            if x >= left:
                p.line([(x, y - 3), (x + 4, y + .5), (x, y + 4)], .95, 1.3)
        glyph(p, here, y + .5, 90, 8, FULL, 1.8)
        p.middle(11.75, f"{info['togo']:,} MI TO GO", .9)
    room = (COLS - 2) // 2
    p.put(0, 12.7, fit(a["city"].upper(), room), MID, "text")
    p.put(-1, 12.7, fit(b["city"].upper(), room), MID, "text")


def _no_route(p, plane, seen):
    if plane["heading"] is not None:
        p.put(0, 10.65, compass(plane["heading"]), face="big")
        p.put(0, 12.7, f"HEADING {round(plane['heading']) % 360:03d}", MID, "text")
    p.middle(10.75, "ROUTE", MID, "text")
    p.middle(11.75, "NOT LISTED", MID, "text")
    p.put(-1, 10.65, seen, face="big")
    p.put(-1, 12.7, "TIME SEEN" if seen == 1 else "TIMES SEEN", MID, "text")


def contact(plane, info, t, panel, others=(), warning=""):
    """One plane, up close. t is seconds since it was picked."""
    p = Pen()
    model, shape, length, span, exact = planes.describe(plane["type"], plane["category"])
    _top(p, "TRACK", t, panel)
    name = fit(name_of(plane), 8)
    col = p.put(0, 1.25, name, face="big") + 1
    who = info["airline"] or info["owner"] or ("MILITARY" if plane["military"] else "")
    p.put(col, 1.3, fit((model or info["model"] or plane["type"] or "TYPE UNKNOWN").upper(), COLS - col), .95, "text")
    p.put(col, 2.3, fit(who.upper(), COLS - col), MID, "text")
    _drawing(p, plane, shape, length, span, t)
    _table(p, plane, span if exact else 0, t, panel)
    p.rule(167)
    if info["from"] and info["to"]:
        _route(p, info, t)
    else:
        _no_route(p, plane, info["seen"])
    if warning:
        prompt(p, warning.upper(), 9)
    else:
        facts = _facts(plane, info, others)
        prompt(p, facts[int(t // 9) % len(facts)], t % 9)
    if on(t, 1, .6):
        look(p, plane["bearing"])
    return p.image()


# ---------- scope ----------

def _spot(bearing, nm):
    dx, dy = _away(bearing)
    return CENTER[0] + dx * nm * PX, CENTER[1] + dy * nm * PX


def _rings(p, panel, fields, busy=()):
    cx, cy = CENTER
    for nm in RINGS:
        p.circle(cx + .5, cy + .5, nm * PX, .5 if nm == 40 else .34, 1, () if nm == 40 else (1, 4))
    for d in range(0, 360, 10):
        dx, dy = _away(d)
        inner = 92 if d % 90 == 0 else 94
        p.line([(cx + .5 + dx * r, cy + .5 + dy * r) for r in (inner, 96)], .5)
    for code, bearing, nm in fields:
        x, y = map(round, _spot(bearing, nm))
        p.line([(x - 2, y + .5), (x + 3, y + .5)], .55)
        p.line([(x + .5, y - 2), (x + .5, y + 3)], .55)
        if not any(-8 < bx - x < 32 and -8 < by - y < 20 for bx, by in busy):  # a plane is on top of it
            p.write(x + 5, y + 1, code, .4, "small")
    p.line([(cx - 4, cy + 4), (cx + .5, cy - 5), (cx + 5, cy + 4)], FULL, 1.3, True)
    if panel["next"] is not None:  # one lit tick, walking round until the next request
        dx, dy = _away(int(panel["next"] * 36) % 36 * 10)
        p.line([(cx + .5 + dx * r, cy + .5 + dy * r) for r in (91, 101)], FULL, 3)


def _place(c):
    """Where a plane is now. Between updates it moves on in steps of 5 seconds."""
    x, y = _spot(c["bearing"], c["miles"] / 1.15078)
    hx, hy = _away(c["heading"] or 0)
    ahead = (c["speed_kt"] or 0) / 3600 * PX * min(c["age"] // 5 * 5, 30)
    return x + hx * ahead, y + hy * ahead


def scope(tracks, t, fields, panel, locked=None, picking=9.0, warning=""):
    """Every plane nearby, drawn and listed. picking: seconds since the closest one was chosen."""
    p = Pen()
    _top(p, "SCOPE", t, panel)
    near = sorted(tracks, key=lambda c: (c["hex"] != locked, c["miles"]))
    _rings(p, panel, fields, [_place(c) for c in near])
    listed = near[:10]
    # The cursor walks up the list and stops on the closest plane.
    cursor = max(0, len(listed) - 1 - max(0, step(picking, 7))) if locked else None
    for i, c in enumerate(near):
        x, y = _place(c)
        if math.hypot(x - CENTER[0], y - CENTER[1]) > 98:
            continue
        chosen = i == cursor
        for j, (bearing, miles) in enumerate(reversed(c["trail"][-6:])):
            q = _spot(bearing, miles / 1.15078)
            p.box(round(q[0]), round(q[1]), 1, 1, .7 - .09 * j)
        glyph(p, x, y, c["heading"] or 0, 7 if chosen else 5.5, FULL if chosen else .75, 1.7 if chosen else 1.2)
        if chosen:
            p.bracket(round(x) - 11.5, round(y) - 11.5, 23, 23, FULL if cursor or on(t, .8, .6) else .45, 5, 1.3)
            if cursor == 0 and c["heading"] is not None and c["speed_kt"]:
                hx, hy = _away(c["heading"])  # small arrows running out along its path
                for j in range(3):
                    r = 17 + 7 * j
                    ax, ay = x + hx * r, y + hy * r
                    lit = step(t, 4) % 4 == j
                    p.line([(ax - hx * 3 - hy * 3, ay - hy * 3 + hx * 3), (ax, ay),
                            (ax - hx * 3 + hy * 3, ay - hy * 3 - hx * 3)], FULL if lit else .3, 1.2)
    p.box(LIST * 8 - 2, 18, 1, 203, .3)
    p.put(LIST, 1.25, f"{len(tracks)} TRACK{'' if len(tracks) == 1 else 'S'}", MID, "text")
    for i, c in enumerate(listed):
        row = f"{fit(name_of(c), 7):<7}{min(99, round(c['miles'])):>3}{compass(c['bearing'], 8):>3}"
        p.put(LIST, 2.4 + i, row, 1 if i == cursor else .8, "bold" if i == cursor else "text", i == cursor)
    if warning:
        prompt(p, warning.upper(), 9)
    elif locked and near:
        prompt(p, f"CLOSEST {name_of(near[0])}, {near[0]['miles']:.0f} MI {compass(near[0]['bearing'])}", picking - 1)
    else:
        prompt(p, "SCANNING", t)
    if locked and near and cursor == 0:
        look(p, near[0]["bearing"])
    return p.image()


def quiet(t, panel, note, recent=(), address=""):
    """Nothing to show: the time, why it's quiet, and the planes seen last."""
    p = Pen()
    _top(p, "SCOPE", t, panel)
    _rings(p, panel, ())
    if panel["clock"]:
        p.box(18, 84, 168, 72, 0)
        x = 24
        for char in panel["clock"][:5]:
            if char == ":":  # a narrow colon that blinks with the seconds
                if on(t, 2, .5):
                    p.box(x + 5, 105, 6, 6, FULL)
                    p.box(x + 5, 129, 6, 6, FULL)
                x += 16
            else:
                x = p.write(x + 2, 88, char, FULL, "big", 2) + 2
    p.box(LIST * 8 - 2, 18, 1, 203, .3)
    p.put(LIST, 1.25, "LAST SEEN", MID, "text")
    for i, (name, at) in enumerate(recent[:10]):
        p.put(LIST, 2.4 + i, f"{fit(name, 7):<8}{at:>5}", .8, "text")
    if not recent:
        p.put(LIST, 2.4, "NOTHING YET", DIM, "text")
    prompt(p, f"{note}. SETTINGS {address}" if address else note, t)
    return p.image()


def fault(t, panel, title, body, checks=(), address=""):
    """Something is wrong, and this says what."""
    p = Pen()
    _top(p, "SIGNAL", t, panel)
    trouble(p, title, body.upper(), t)
    for i, (label, state) in enumerate(checks):
        p.entry(7, 9.4 + i, 25, label + " ", " " + state, FULL if state != "OK" else MID, face="text" if state == "OK" else "bold")
    prompt(p, f"SETTINGS {clean(address)}" if address else "STANDING BY", t)
    return p.image()
