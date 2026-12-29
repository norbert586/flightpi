"""The screens every project needs: starting, trouble, WiFi setup and the PIN."""

from functools import lru_cache

import cairo

from .ink import Pen


def _wrap(p, text, size, room, most):
    out, line = [], ""
    for word in str(text).split():
        longer = (line + " " + word).strip()
        if line and p.width(longer, size, track=.3) > room:
            out.append(line)
            line = word
        else:
            line = longer
    out.append(line)
    if len(out) > most:
        out = out[:most - 1] + [" ".join(out[most - 1:])]
    return [p.fit(x, room, size, track=.3) for x in out if x]


def trouble(p, title, body, t=0):
    """A band across the middle between two hazard stripes."""
    p.box(0, 74, 320, 100, 0)
    p.hatch(0, 74, 320, 9, 1, 12, 5, t * 10)
    p.hatch(0, 165, 320, 9, 1, 12, 5, t * 10)
    size = 30 if p.width(title, 30, True, True) < 300 else 20
    lines = _wrap(p, body, 13, 296, 2)
    p.text(160, 118 if len(lines) < 2 else 112, title, size, 1.15, True, True, "m")
    for i, line in enumerate(lines):
        p.text(160, (140 if len(lines) < 2 else 134) + 18 * i, line, 13, .85, anchor="m", track=.3)


def message(title, body="", t=0):
    p = Pen()
    trouble(p, title.upper(), body, t)
    return p.image()


def starting(body, t=0):
    p = Pen()
    p.bracket(60, 78, 200, 84, .8, 9, 1.3)
    p.text(160, 122, "FLIGHTPI", 26, 1.1, True, True, "m")
    p.text(160, 145, body, 12, .7, anchor="m", track=.4)
    p.hatch(60, 172, 200, 6, .7, 7, 2.5, t * 12)
    return p.image()


def pin(code, address):
    p = Pen()
    p.text(10, 26, "PIN", 21, 1.15, True, True)
    p.bracket(34, 62, 252, 92, .8, 10, 1.4)
    for i, digit in enumerate(code):
        p.text(70 + 60 * i, 128, digit, 60, 1.1, True, True, "m")
    p.text(160, 186, "TYPE THIS ON YOUR PHONE", 13, .85, anchor="m", track=.4)
    p.text(160, 214, address, 13, .6, True, True, "m")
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
    cells = _qr(f"WIFI:T:WPA;S:{name};P:{password};;")
    unit, x0, y0 = 165 // len(cells), 10, 38
    p.box(x0, y0, len(cells) * unit, len(cells) * unit)
    p.c.set_source_rgb(0, 0, 0)
    p.c.set_antialias(cairo.ANTIALIAS_NONE)
    for r, row in enumerate(cells):
        for c, dark in enumerate(row):
            if dark:
                p.c.rectangle(x0 + c * unit, y0 + r * unit, unit, unit)
    p.c.fill()
    p.c.set_antialias(cairo.ANTIALIAS_DEFAULT)
    x = 188
    p.text(10, 26, "JOIN WIFI", 21, 1.15, True, True)
    p.line([(x, 39), (312, 39)], .4)
    p.text(x, 56, "1  SCAN", 14, 1, True, True)
    p.text(x, 73, p.fit(name, 124, 11), 11, .6)
    p.text(x, 94, password, 17, 1.1, True, True)
    p.line([(x, 110), (312, 110)], .4)
    p.text(x, 127, "2  OPEN", 14, 1, True, True)
    p.text(x, 148, address, 17, 1.1, True, True)
    p.line([(x, 164), (312, 164)], .4)
    p.hatch(x, 172, 124, 10, .8, 7, 3, t * 12)
    if note:
        for i, line in enumerate(_wrap(p, note, 12, 300, 2)):
            p.text(160, 218 + 15 * i, line, 12, 1.1, anchor="m", track=.2)
    else:
        p.text(x, 199, "WAITING FOR PHONE", 10, .7, track=.2)
    return p.image()
