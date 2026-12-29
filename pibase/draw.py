"""The screens every project needs: starting, trouble, WiFi setup and the PIN."""

from functools import lru_cache

import cairo

from .ink import COLS, DIM, EDGE, FULL, MID, Pen, clean, fit, on, step, typed


def header(p, title, clock="", lamps=()):
    """Top line: a name, a few small lights, and the time. lamps: (label, lit now)."""
    p.box(0, 0, EDGE, 16)
    col = p.put(0, 0, f"{title} ", 1, "bold", True) + 1
    for label, lit in lamps:
        x = EDGE + col * 8 + 1
        if lit:
            p.box(x, 5, 6, 6, FULL)
        else:
            p.line([(x + .5, 5.5), (x + 5.5, 5.5), (x + 5.5, 10.5), (x + .5, 10.5)], DIM, 1, True)
        col = p.put(col + 1, 0, label, MID if lit else DIM, "text") + 1
    p.put(-1, 0, clock, MID)
    p.rule(17)


def prompt(p, text, t):
    """Bottom line: something being typed, with a cursor."""
    p.rule(221)
    p.put(0, 14, ">", MID, "text")
    shown = typed(fit(text, COLS - 3), t)
    end = p.put(2, 14, shown, .9, "text")
    if len(shown) < len(text) or on(t, 1.1, .55):
        p.box(EDGE + end * 8, 226, 7, 12, .9)


def _wrap(text, room, most):
    out, line = [], ""
    for word in clean(text).split():
        longer = (line + " " + word).strip()
        if line and len(longer) > room:
            out.append(line)
            line = word
        else:
            line = longer
    out.append(line)
    if len(out) > most:
        out = out[:most - 1] + [" ".join(out[most - 1:])]
    return [fit(x, room) for x in out if x]


def trouble(p, title, body, t=0):
    """A flashing bar with the problem, and what it means under it."""
    title = fit(title, COLS - 4)
    p.middle(4, title, FULL, "big" if len(title) < 19 else "bold", on(t, 1.2, .6))
    for i, line in enumerate(_wrap(body, 38, 3)):
        p.middle(7 + i, line, .9, "text")


def message(title, body="", t=0, note="ONE MOMENT"):
    p = Pen()
    header(p, "FLIGHTPI")
    trouble(p, title.upper(), body, t)
    prompt(p, note, t)
    return p.image()


def starting(checks, t=0, note="STARTING"):
    """A checklist, printed one line at a time. checks: (label, state)."""
    p = Pen()
    header(p, "FLIGHTPI")
    for i, (label, state) in enumerate(checks[:9]):
        since = t - .25 * i
        if since < 0:
            break
        done = state != "LOOKING"
        p.entry(1, 2 + i, 33, label + " ", " " + state if since > .2 else "", .9 if done else FULL,
                face="text" if done else "bold")
        if not done:
            _marching(p, 35, 2 + i, t)
    prompt(p, note, t)
    return p.image()


def _marching(p, col, row, t):
    """Three small arrows that light one after another: still working on it."""
    for i in range(3):
        p.put(col + i, row, "›", FULL if step(t, 4) % 4 == i else .3)


def pin(code, address, t=0):
    p = Pen()
    header(p, "PIN")
    for i, digit in enumerate(code):
        x = 36 + 64 * i
        p.line([(x + .5, 56.5), (x + 55.5, 56.5), (x + 55.5, 135.5), (x + .5, 135.5)], DIM, 1, True)
        p.write(x + 12, 64, digit, FULL, "big", 2)
    p.middle(10, "TYPE THIS ON YOUR PHONE", .9)
    p.middle(12, address, MID, "text")
    prompt(p, "WAITING FOR PIN", t)
    return p.image()


@lru_cache(maxsize=4)
def _qr(text):
    import qrcode
    code = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(text)
    code.make(fit=True)
    return code.get_matrix()


def setup(name, password, address, note="", t=0):
    """Hotspot screen. Scanning the code joins the Pi's own WiFi."""
    p = Pen()
    header(p, "WIFI SETUP")
    cells = _qr(f"WIFI:T:WPA;S:{name};P:{password};;")
    unit, x0, y0 = 165 // len(cells), 8, 32
    p.box(x0, y0, len(cells) * unit, len(cells) * unit)
    p.c.set_source_rgb(0, 0, 0)
    p.c.set_antialias(cairo.ANTIALIAS_NONE)
    for r, row in enumerate(cells):
        for c, dark in enumerate(row):
            if dark:
                p.c.rectangle(x0 + c * unit, y0 + r * unit, unit, unit)
    p.c.fill()
    p.c.set_antialias(cairo.ANTIALIAS_DEFAULT)
    p.put(23, 2, "1 SCAN TO JOIN")
    p.put(25, 3, fit(name, 15), MID, "text")
    p.put(25, 4, password)
    p.put(23, 6, "2 OPEN")
    p.put(25, 7, address)
    p.put(23, 9, "3 PICK YOUR WIFI")
    if note:
        for i, line in enumerate(_wrap(note, 16, 3)):
            p.put(23, 10.75 + i, line, FULL, "bold", on(t, 1.2, .6))
    prompt(p, "WAITING FOR YOUR PHONE", t)
    return p.image()
