"""Drawing for a one-color terminal: one ink, any strength, on true black.

Text sits on a grid of 39 columns by 15 rows, like an old terminal. Motion is made of small
on/off and one-step changes (see `on`, `step` and `typed`); nothing glides.
Lettering is Terminus, a terminal typeface (see fonts/LICENSE.txt).
"""

import gzip
import math
import struct
import unicodedata
from functools import lru_cache
from pathlib import Path

import cairo
from PIL import Image

W, H = 320, 240
COLS, ROWS, EDGE = 39, 15, 4  # EDGE: pixels kept free at the left and right
INKS = {"amber": (255, 168, 32), "green": (70, 255, 120), "ice": (168, 214, 255)}
TAU = 2 * math.pi

DIM, MID, FULL = .42, .72, 1.05  # the three strengths used for text


# ---------- motion ----------

def on(t, every=1.0, part=.5):
    """A blinking light: True for the first part of every period."""
    return t % every < every * part


def step(t, per_second):
    """A counter that goes up in whole steps."""
    return int(t * per_second)


def typed(text, t, speed=26):
    """Text as if someone is typing it."""
    return text[:max(0, int(t * speed))]


# ---------- lettering ----------

class Font:
    """A Linux console font (.psf). Every character is the same size."""

    def __init__(self, name):
        data = gzip.decompress((Path(__file__).parent / "fonts" / f"{name}.psf.gz").read_bytes())
        self.chars = {}
        if data[:2] == b"\x36\x04":  # version 1: always 8 wide
            self.w, self.h, start, count = 8, data[3], 4, 512 if data[2] & 1 else 256
            self._size = self.h
            table, glyph = data[start + count * self._size:], 0
            for (code,) in struct.iter_unpack("<H", table[:len(table) // 2 * 2]):
                if code == 0xFFFF:
                    glyph += 1
                elif code != 0xFFFE:
                    self.chars.setdefault(chr(code), glyph)
        else:
            _, _, start, _, count, self._size, self.h, self.w = struct.unpack_from("<8I", data)
            for glyph, codes in enumerate(data[start + count * self._size:].split(b"\xff")[:count]):
                for char in codes.split(b"\xfe")[0].decode("utf-8", "ignore"):
                    self.chars.setdefault(char, glyph)
        self._bits = data[start:start + count * self._size]

    @lru_cache(maxsize=600)  # noqa: B019 - the four fonts live as long as the program
    def mask(self, char, scale=1):
        glyph = self.chars.get(char)
        if glyph is None:  # try without the accent, then give up
            glyph = self.chars.get(unicodedata.normalize("NFD", char)[0], self.chars["?"])
        wide = (self.w + 7) // 8
        stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, self.w * scale)
        out = bytearray(stride * self.h * scale)
        for y in range(self.h):
            row = self._bits[glyph * self._size + y * wide:][:wide]
            for x in range(self.w):
                if row[x // 8] >> (7 - x % 8) & 1:
                    for sy in range(scale):
                        at = (y * scale + sy) * stride + x * scale
                        out[at:at + scale] = b"\xff" * scale
        return cairo.ImageSurface.create_for_data(out, cairo.FORMAT_A8, self.w * scale, self.h * scale, stride)


@lru_cache(maxsize=None)
def font(name):
    return Font(name)


def clean(text):
    return " ".join(str(text or "").split())


def fit(text, room):
    """Shorten text to a number of characters."""
    text = clean(text)
    return text if len(text) <= room else text[:max(0, room - 1)].rstrip() + "…"


# ---------- the pen ----------

class Pen:
    def __init__(self, ink="amber"):
        self.ink = [c / 255 for c in INKS[ink]]
        self.surface = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
        self.c = cairo.Context(self.surface)
        self.c.set_line_join(cairo.LINE_JOIN_ROUND)
        self.box(0, 0, W, H, 0)

    def image(self):
        self.surface.flush()
        data = bytes(self.surface.get_data())
        return Image.frombuffer("RGB", (W, H), data, "raw", "BGRX", self.surface.get_stride(), 1)

    def lit(self, k):
        """Set the strength. 1 is full; a little over 1 pushes toward white."""
        if k > 1:
            self.c.set_source_rgb(*(v + (1 - v) * (k - 1) for v in self.ink))
        else:
            self.c.set_source_rgb(*(v * k for v in self.ink))

    # ---------- text ----------

    def write(self, x, y, text, k=FULL, face="text", scale=1):
        """Text with its top left corner at a pixel. Returns where it ends."""
        letters = font(face)
        self.lit(k)
        for char in text:
            if char != " ":
                self.c.mask_surface(letters.mask(char, scale), x, y)
            x += letters.w * scale
        return x

    def put(self, col, row, text, k=FULL, face="bold", flip=False):
        """Text on the grid. A negative col counts from the right edge. Big text is 2 by 2 cells.
        A row can be a fraction, to leave a little space around a line.

        flip prints black on a solid bar. Returns the column after the text.
        """
        text = str(text)
        each = 2 if face == "big" else 1
        if col < 0:
            col = COLS + 1 + col - len(text) * each
        x, y = EDGE + col * 8, int(row * 16)
        if flip:
            self.box(x - 1, y, len(text) * 8 * each + 2, 16 * each, k)
        self.write(x, y, text, 0 if flip else k, face)
        return col + len(text) * each

    def middle(self, row, text, k=FULL, face="bold", flip=False):
        """Text centered on the screen."""
        letters = font(face)
        x, wide = (W - len(text) * letters.w) // 2, len(text) * letters.w
        if flip:
            self.box(x - 8, int(row * 16), wide + 16, letters.h, k)
        self.write(x, int(row * 16), text, 0 if flip else k, face)

    def entry(self, col, row, wide, label, value, k=FULL, flip=False, face="bold"):
        """A label, dots, then a value, filling `wide` columns."""
        value = fit(value, wide - len(label) - 1)
        self.put(col, row, label, MID, "text")
        gap = wide - len(label) - len(value)
        self.put(col + len(label), row, "·" * gap, .3, "text")
        self.put(col + wide - len(value), row, value, k, face, flip)

    def rule(self, y, k=DIM, x0=0, x1=W):
        self.box(x0, y, x1 - x0, 1, k)

    # ---------- shapes ----------

    def _path(self, points):
        self.c.move_to(*points[0])
        for p in points[1:]:
            self.c.line_to(*p)

    def line(self, points, k=1, w=1, close=False, dash=()):
        self.lit(k)
        self.c.set_line_width(w)
        self.c.set_dash(dash)
        self._path(points)
        if close:
            self.c.close_path()
        self.c.stroke()
        self.c.set_dash(())

    def fill(self, points, k=1):
        self.lit(k)
        self._path(points)
        self.c.close_path()
        self.c.fill()

    def box(self, x, y, w, h, k=1):
        self.lit(k)
        self.c.rectangle(x, y, w, h)
        self.c.fill()

    def circle(self, x, y, r, k=1, w=1, dash=()):
        self.lit(k)
        self.c.set_line_width(w)
        self.c.set_dash(dash)
        self.c.new_sub_path()
        self.c.arc(x, y, r, 0, TAU)
        self.c.stroke()
        self.c.set_dash(())

    def dot(self, x, y, r, k=1):
        self.lit(k)
        self.c.new_sub_path()
        self.c.arc(x, y, r, 0, TAU)
        self.c.fill()

    def bracket(self, x, y, w, h, k=1, arm=6, lw=1):
        for sx, sy, dx, dy in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
            self.line([(sx + dx * arm, sy), (sx, sy), (sx, sy + dy * arm)], k, lw)
