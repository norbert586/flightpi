"""Drawing for a one-color instrument screen: one ink, any strength, on true black.

Lettering is B612, the typeface Airbus had made for its cockpit displays.
"""

import math

import cairo
from PIL import Image

W, H = 320, 240
INKS = {"amber": (255, 168, 32), "green": (70, 255, 120), "ice": (168, 214, 255)}
TAU = 2 * math.pi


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

    def circle(self, x, y, r, k=1, w=1):
        self.lit(k)
        self.c.set_line_width(w)
        self.c.new_sub_path()
        self.c.arc(x, y, r, 0, TAU)
        self.c.stroke()

    def dot(self, x, y, r, k=1):
        self.lit(k)
        self.c.new_sub_path()
        self.c.arc(x, y, r, 0, TAU)
        self.c.fill()

    def hatch(self, x, y, w, h, k=.6, step=4, lw=1.2, shift=0):
        c = self.c
        c.save()
        c.rectangle(x, y, w, h)
        c.clip()
        self.lit(k)
        c.set_line_width(lw)
        i = -h + shift % step - step
        while i < w + step:
            c.move_to(x + i, y + h)
            c.line_to(x + i + h, y)
            i += step
        c.stroke()
        c.restore()

    def bracket(self, x, y, w, h, k=1, arm=6, lw=1.2):
        for sx, sy, dx, dy in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
            self.line([(sx + dx * arm, sy), (sx, sy), (sx, sy + dy * arm)], k, lw)

    # ---------- lettering ----------

    def _font(self, size, bold, mono):
        self.c.select_font_face("B612 Mono" if mono else "B612", cairo.FONT_SLANT_NORMAL,
                                cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        self.c.set_font_size(size)

    def _step(self, char, full):
        """Even spacing, but dots, commas and colons sit close, like on an instrument."""
        return full * (.56 if char in ".:," else .62 if char == " " else 1)

    def width(self, text, size, bold=False, mono=False, track=0):
        self._font(size, bold, mono)
        if mono:
            full = self.c.text_extents("0")[4]
            return sum(self._step(ch, full) for ch in text) + track * len(text)
        return self.c.text_extents(text)[4] + track * len(text)

    def fit(self, text, room, size, bold=False, mono=False, track=0):
        """Shorten text until it fits."""
        text = " ".join(str(text or "").split())
        if self.width(text, size, bold, mono, track) <= room:
            return text
        while text and self.width(text + "…", size, bold, mono, track) > room:
            text = text[:-1]
        return text.rstrip() + "…"

    def _put(self, x, y, text, mono, track):
        c = self.c
        if not mono and not track:
            c.move_to(x, y)
            c.show_text(text)
            return
        full = c.text_extents("0")[4]
        for char in text:
            e = c.text_extents(char)
            step = self._step(char, full) if mono else e[4]
            if mono and char in ".:,":
                c.move_to(x + step / 2 - e[0] - e[2] / 2, y)
            else:
                c.move_to(x - (full - step) / 2 if mono else x, y)
            c.show_text(char)
            x += step + track

    def text(self, x, y, text, size, k=1, bold=False, mono=False, anchor="l", track=0):
        """Draw text with its baseline at y. anchor: l, m or r. Returns its width."""
        w = self.width(text, size, bold, mono, track)
        self.lit(k)
        self._put(x - {"l": 0, "m": w / 2, "r": w}[anchor], y, text, mono, track)
        return w

    def flag(self, x, y, text, size=14, h=19):
        """A solid label whose point sits at (x, y)."""
        w, n = self.width(text, size, True, True) + 8, h / 2
        self.fill([(x, y), (x + n, y - n), (x + n + w, y - n), (x + n + w, y + n), (x + n, y + n)])
        self.c.set_source_rgb(0, 0, 0)
        self._put(x + n + 4, y + size * .36, text, True, 0)


def ease(t):
    """0 to 1, quick at first and settling at the end."""
    t = max(0, min(1, t))
    return 1 - (1 - t) ** 3
