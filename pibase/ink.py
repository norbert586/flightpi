"""Drawing for an instrument panel: thin sharp lines, engraved words, and colors with jobs.

Lettering is Saira Condensed for names and values, Saira Semi Condensed for labels
(see fonts/LICENSE.txt).
"""

import math
import unicodedata
from functools import lru_cache
from pathlib import Path

import cairo
from PIL import Image, ImageDraw, ImageFont

W, H = 320, 240
TAU = 2 * math.pi

# The panel itself
PANEL, LIGHT_EDGE, DARK_EDGE, GLASS = "#38465A", "#66788F", "#18202A", "#05080C"
ENGRAVED, QUIET = "#DCE1E6", "#93A2B4"  # titles on the panel, and small print
# What's in the windows
NAME = "#ECEDE8"      # warm white: what something is called
LIVE = "#A9E6C1"      # soft green: a value that's live right now
TRACKED = "#7BE0A6"   # the plane being followed
INFO = "#8CCBE2"      # blue: the route, times and addresses
TROUBLE = "#F0A53C"   # amber: only when something is wrong

FACES = {"value": "SairaCondensed-Medium", "label": "SairaSemiCondensed-Medium", "title": "SairaSemiCondensed-SemiBold"}


@lru_cache(maxsize=None)
def rgb(color):
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def clean(text):
    return " ".join(str(text or "").split())


# ---------- lettering ----------

FINE = 4  # letters are drawn this many times too big, then shrunk, so they can sit between pixels


@lru_cache(maxsize=64)
def _font(face, size):
    path = Path(__file__).parent / "fonts" / f"{FACES[face]}.ttf"
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


@lru_cache(maxsize=2000)
def _letter(char):
    """The character, or the closest thing the font has."""
    font = _font("value", 40)
    missing = bytes(font.getmask("\U0010ffff"))
    for option in (char, unicodedata.normalize("NFD", char)[0]):
        if option.isspace() or bytes(font.getmask(option)) != missing:
            return option
    return "?"


@lru_cache(maxsize=1000)
def _places(text, face, size, spacing):
    """Where each letter starts, and the width of it all."""
    font, x, places = _font(face, 200), 0, []
    for char in text:
        places.append(x)
        x += font.getlength(char) * size / 200 + spacing
    return places, x - spacing if text else 0


def width(text, size, face="value", spacing=0):
    return _places("".join(map(_letter, clean(text))), face, size, spacing)[1]


def fit(text, room, size, face="value", spacing=0):
    """Shorten text to a number of pixels."""
    text = clean(text)
    if width(text, size, face, spacing) <= room:
        return text
    while text and width(text + "…", size, face, spacing) > room:
        text = text[:-1].rstrip()
    return text + "…"


def wrap(text, room, size, face="label", most=3):
    lines, line = [], ""
    for word in clean(text).split():
        longer = f"{line} {word}".strip()
        if line and width(longer, size, face) > room:
            lines.append(line)
            line = word
        else:
            line = longer
    lines.append(line)
    if len(lines) > most:
        lines[most - 1:] = [" ".join(lines[most - 1:])]
    return [fit(x, room, size, face) for x in lines if x]


@lru_cache(maxsize=200)
def _mask(text, face, size, spacing, dx, dy):
    """Text as a stencil. dx, dy: quarter pixels to move it by. The baseline is `above` pixels down."""
    places, wide = _places(text, face, size, spacing)
    above = math.ceil(size * 1.1)
    w, h = (math.ceil(wide) + 8) // 4 * 4 + 4, above + math.ceil(size * .4)
    big = Image.new("L", (w * FINE, h * FINE))
    pen, font = ImageDraw.Draw(big), _font(face, size * FINE)
    for char, x in zip(text, places, strict=True):
        pen.text((round((x + 2) * FINE) + dx, above * FINE + dy), char, 255, font, "ls")
    data = bytearray(big.reduce(FINE).tobytes())
    return cairo.ImageSurface.create_for_data(data, cairo.FORMAT_A8, w, h, w), above


# ---------- the pen ----------

class Pen:
    def __init__(self, start=None):
        """A fresh panel, or a copy of `start` to draw on."""
        self.surface = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
        self.c = cairo.Context(self.surface)
        self.c.set_line_join(cairo.LINE_JOIN_ROUND)
        if start:
            self.c.set_source_surface(start.surface)
            self.c.paint()
        else:
            self.box(0, 0, W, H, PANEL)

    def image(self):
        self.surface.flush()
        data = bytes(self.surface.get_data())
        return Image.frombuffer("RGB", (W, H), data, "raw", "BGRX", self.surface.get_stride(), 1)

    def text(self, x, y, text, size, color=NAME, face="value", align="start", spacing=0, room=None):
        """Text on a baseline. x is its start, middle or end. Returns its width."""
        text = "".join(map(_letter, fit(text, room, size, face, spacing) if room else clean(text)))
        wide = _places(text, face, size, spacing)[1]
        x -= {"start": 0, "middle": wide / 2, "end": wide}[align]
        qx, qy = round(x * FINE), round(y * FINE)
        mask, above = _mask(text, face, size, spacing, qx % FINE, qy % FINE)
        self.c.set_source_rgb(*rgb(color))
        self.c.mask_surface(mask, qx // FINE - 2, qy // FINE - above)
        return wide

    def shrink(self, x, y, text, size, color, room, spacing=0, align="start"):
        """A big name that gets smaller, down to half, before it's cut short."""
        while size > 17 and width(text, size, "value", spacing) > room:
            size -= 1
        return self.text(x, y, text, size, color, "value", align, spacing, room)

    # ---------- shapes ----------

    def _path(self, points):
        self.c.move_to(*points[0])
        for p in points[1:]:
            self.c.line_to(*p)

    def _stroke(self, color, w, dash):
        self.c.set_source_rgb(*rgb(color))
        self.c.set_line_width(w)
        self.c.set_dash(dash)
        self.c.stroke()
        self.c.set_dash(())

    def lines(self, many, color, w=1, dash=()):
        """Several separate lines, each a list of points."""
        for points in many:
            self._path(points)
        self._stroke(color, w, dash)

    def fill(self, many, color):
        """Solid shapes, each a list of points."""
        for points in many:
            self._path(points)
            self.c.close_path()
        self.c.set_source_rgb(*rgb(color))
        self.c.fill()

    def box(self, x, y, w, h, color):
        self.c.set_source_rgb(*rgb(color))
        self.c.rectangle(x, y, w, h)
        self.c.fill()

    def circle(self, x, y, r, color, w=1, dash=()):
        self.c.new_sub_path()
        self.c.arc(x, y, r, 0, TAU)
        self._stroke(color, w, dash)

    # ---------- panel parts ----------

    def window(self, x, y, w, h, color=GLASS):
        """Recessed into the panel: dark edge above and left, light edge below and right."""
        self.box(x - 1, y - 1, w + 2, h + 2, DARK_EDGE)
        self.box(x - 1, y + h, w + 2, 1, LIGHT_EDGE)
        self.box(x + w, y - 1, 1, h + 2, LIGHT_EDGE)
        self.box(x, y, w, h, color)

    def engrave(self, x0, x1, y, title):
        """A title with a line running into it from both sides."""
        middle, half = (x0 + x1) / 2, width(title, 10, "title", .8) / 2 + 6
        left, right = round(middle - half), round(middle + half)
        self.box(x0, y, left - x0, 1, QUIET)
        self.box(right, y, x1 - right, 1, QUIET)
        self.box(x0, y, 1, 4, QUIET)
        self.box(x1 - 1, y, 1, 4, QUIET)
        self.text(middle + .4, y + 3.6, title, 10, ENGRAVED, "title", "middle", .8)
