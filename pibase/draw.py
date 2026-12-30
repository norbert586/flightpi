"""The screens every project needs: starting, messages, WiFi setup and the PIN."""

from functools import lru_cache

import cairo

from .ink import INFO, LIVE, NAME, QUIET, TROUBLE, Pen, wrap


def heading(p, title, color=NAME, room=286):
    """The window along the top, with a name in it."""
    p.window(8, 8, 304, 38)
    p.shrink(17, 38.5, title, 34, color, room, .4)


def aside(p, small, value=""):
    """Right side of the top window: small print, with something to read under it."""
    p.box(146, 14, 1, 26, "#222C37")
    p.text(156, 24.5, small, 11, QUIET, "label", spacing=.2, room=147)
    p.text(156, 40, value, 15, INFO, spacing=.3, room=147)


def message(title, body="", trouble=False):
    p = Pen()
    heading(p, title.upper(), TROUBLE if trouble else NAME)
    p.window(8, 54, 304, 178)
    lines = wrap(body, 270, 19, "label", 5)
    for i, line in enumerate(lines):
        p.text(160, 150 + (i - (len(lines) - 1) / 2) * 27, line, 19, NAME, "label", "middle")
    return p.image()


def starting(checks):
    """A checklist. checks: (label, state), where the state is LOOKING while it's not done."""
    p = Pen()
    heading(p, "STARTING")
    p.window(8, 54, 304, 178)
    for i, (label, state) in enumerate(checks[:5]):
        y = 82 + i * 33
        p.text(24, y, label, 15, QUIET, "label", spacing=.4, room=130)
        p.text(296, y, state, 20, INFO if state == "LOOKING" else LIVE, align="end", spacing=.3, room=130)
        p.box(24, y + 10, 272, 1, "#19222C")
    return p.image()


def pin(code, address):
    p = Pen()
    heading(p, "PIN", room=120)
    aside(p, "SETTINGS PAGE", address)
    p.engrave(8, 312, 58, "TYPE THIS ON YOUR PHONE")
    for i, digit in enumerate(code):
        p.window(8 + 78 * i, 70, 70, 162)
        p.text(43 + 78 * i, 189, digit, 108, NAME, align="middle")
    return p.image()


@lru_cache(maxsize=4)
def _qr(text):
    import qrcode
    code = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(text)
    code.make(fit=True)
    return code.get_matrix()


def setup(name, password, address, note=""):
    """Hotspot screen. Scanning the code joins the Pi's own WiFi."""
    p = Pen()
    heading(p, "WIFI SETUP")
    cells = _qr(f"WIFI:T:WPA;S:{name};P:{password};;")
    p.window(8, 54, 183, 178, "#FFFFFF")
    unit = 178 // len(cells)
    x0, y0 = 8 + (183 - len(cells) * unit) // 2, 54 + (178 - len(cells) * unit) // 2
    p.c.set_source_rgb(0, 0, 0)
    p.c.set_antialias(cairo.ANTIALIAS_NONE)
    for r, row in enumerate(cells):
        for c, dark in enumerate(row):
            if dark:
                p.c.rectangle(x0 + c * unit, y0 + r * unit, unit, unit)
    p.c.fill()
    p.c.set_antialias(cairo.ANTIALIAS_DEFAULT)

    for y, title in ((58, "1 SCAN TO JOIN"), (120, "2 OPEN"), (182, "3 PICK YOUR WIFI")):
        p.engrave(201, 312, y, title)
        p.window(201, y + 12, 111, 38)
    p.text(256.5, 85, name, 13, QUIET, "label", "middle", room=103)
    p.text(256.5, 102, password, 17, NAME, align="middle", spacing=.5, room=103)
    p.text(256.5, 158, address, 21, INFO, align="middle", spacing=.3, room=103)
    lines = wrap(note, 105, 10.5, "label")
    for i, line in enumerate(lines):
        p.text(256.5, 216.5 + (i - (len(lines) - 1) / 2) * 11.5, line, 10.5, TROUBLE, "label", "middle")
    if not note:
        p.text(256.5, 218, "ON YOUR PHONE", 13, QUIET, "label", "middle")
    return p.image()
