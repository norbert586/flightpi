"""Wireframe aircraft, built from rough real proportions.

Each ICAO type code maps to a basic shape plus its length and wingspan in meters.
Model axes: x forward, y right, z up.
"""

import math

import numpy as np

# shape: body width as a share of length, then wing position, chord, sweep and so on.
SHAPES = {
    "wide":     {"d": .094, "wx": .335, "rc": .20, "tc": .028, "sw": 33, "dh": 7, "eng": [(.33, .058, .094)], "rake": True},
    "narrow":   {"d": .092, "wx": .36, "rc": .166, "tc": .034, "sw": 26, "dh": 5, "eng": [(.32, .054, .10)], "wl": .05},
    "quad":     {"d": .086, "wx": .30, "rc": .20, "tc": .032, "sw": 37, "dh": 6, "eng": [(.34, .044, .078), (.61, .044, .078)]},
    "jumbo":    {"d": .086, "wx": .30, "rc": .20, "tc": .032, "sw": 38, "dh": 6, "hump": True,
                 "eng": [(.34, .042, .074), (.61, .042, .074)]},
    "airlift":  {"d": .125, "wx": .34, "rc": .20, "tc": .05, "sw": 26, "dh": -3, "high": True, "ttail": True, "wl": .045,
                 "eng": [(.30, .05, .10), (.55, .05, .10)]},
    "regional": {"d": .075, "wx": .47, "rc": .15, "tc": .034, "sw": 26, "dh": 3, "rear": (.065, .042, .11), "ttail": True, "wl": .034},
    "bizjet":   {"d": .10, "wx": .43, "rc": .17, "tc": .04, "sw": 28, "dh": 3, "rear": (.085, .056, .16), "ttail": True, "wl": .05},
    "turbo":    {"d": .10, "wx": .38, "rc": .10, "tc": .05, "sw": 3, "dh": 2, "props": [(.30, .15, .17)], "high": True, "ttail": True},
    "hercules": {"d": .135, "wx": .33, "rc": .16, "tc": .08, "sw": 2, "dh": 2, "props": [(.25, .14, .14), (.50, .14, .14)], "high": True},
    "kingair":  {"d": .11, "wx": .34, "rc": .16, "tc": .08, "sw": 4, "dh": 5, "props": [(.31, .17, .24)], "ttail": True},
    "single":   {"d": .15, "wx": .27, "rc": .20, "tc": .14, "sw": 0, "dh": 2, "nose": .23, "high": True, "ga": True},
    "lowwing":  {"d": .15, "wx": .30, "rc": .20, "tc": .12, "sw": 0, "dh": 6, "nose": .24, "ga": True},
    "pc12":     {"d": .115, "wx": .36, "rc": .15, "tc": .08, "sw": 1, "dh": 5, "nose": .18, "ttail": True, "ga": True},
    "fighter":  {"d": .085, "wx": .42, "rc": .34, "tc": .07, "sw": 38, "dh": -1, "fighter": True},
    "attack":   {"d": .085, "wx": .36, "rc": .17, "tc": .12, "sw": 0, "dh": 5, "rear": (.09, .075, .17), "twin": True},
    "heli":     {"d": .155, "heli": True},
}

# type code: (name, shape, length m, wingspan or rotor m)
TYPES = {
    "A19N": ("AIRBUS A319NEO", "narrow", 33.8, 35.8), "A20N": ("AIRBUS A320NEO", "narrow", 37.6, 35.8),
    "A21N": ("AIRBUS A321NEO", "narrow", 44.5, 35.8), "A319": ("AIRBUS A319", "narrow", 33.8, 35.8),
    "A320": ("AIRBUS A320", "narrow", 37.6, 35.8), "A321": ("AIRBUS A321", "narrow", 44.5, 35.8),
    "BCS1": ("AIRBUS A220-100", "narrow", 35.0, 35.1), "BCS3": ("AIRBUS A220-300", "narrow", 38.7, 35.1),
    "B712": ("BOEING 717", "regional", 37.8, 28.4), "B737": ("BOEING 737-700", "narrow", 33.6, 35.8),
    "B738": ("BOEING 737-800", "narrow", 39.5, 35.8), "B739": ("BOEING 737-900", "narrow", 42.1, 35.8),
    "B38M": ("BOEING 737 MAX 8", "narrow", 39.5, 35.9), "B39M": ("BOEING 737 MAX 9", "narrow", 42.2, 35.9),
    "P8": ("P-8 POSEIDON", "narrow", 39.5, 37.6), "B752": ("BOEING 757-200", "narrow", 47.3, 38.1),
    "B753": ("BOEING 757-300", "narrow", 54.4, 38.1), "E170": ("EMBRAER 170", "narrow", 29.9, 26.0),
    "E75L": ("EMBRAER 175", "narrow", 31.7, 28.7), "E75S": ("EMBRAER 175", "narrow", 31.7, 26.0),
    "E190": ("EMBRAER 190", "narrow", 36.2, 28.7), "E195": ("EMBRAER 195", "narrow", 38.7, 28.7),
    "A306": ("AIRBUS A300", "wide", 54.1, 44.8), "A332": ("AIRBUS A330-200", "wide", 58.8, 60.3),
    "A333": ("AIRBUS A330-300", "wide", 63.7, 60.3), "A339": ("AIRBUS A330-900", "wide", 63.7, 64.0),
    "A359": ("AIRBUS A350-900", "wide", 66.8, 64.8), "A35K": ("AIRBUS A350-1000", "wide", 73.8, 64.8),
    "B762": ("BOEING 767-200", "wide", 48.5, 47.6), "B763": ("BOEING 767-300", "wide", 54.9, 47.6),
    "B764": ("BOEING 767-400", "wide", 61.4, 51.9), "B772": ("BOEING 777-200", "wide", 63.7, 60.9),
    "B77L": ("BOEING 777-200LR", "wide", 63.7, 64.8), "B77W": ("BOEING 777-300ER", "wide", 73.9, 64.8),
    "B788": ("BOEING 787-8", "wide", 56.7, 60.1), "B789": ("BOEING 787-9", "wide", 62.8, 60.1),
    "B78X": ("BOEING 787-10", "wide", 68.3, 60.1), "A343": ("AIRBUS A340-300", "quad", 63.7, 60.3),
    "A388": ("AIRBUS A380", "quad", 72.7, 79.8), "K35R": ("KC-135R", "quad", 41.5, 39.9),
    "B744": ("BOEING 747-400", "jumbo", 70.7, 64.4), "B748": ("BOEING 747-8", "jumbo", 76.3, 68.4),
    "C17": ("C-17 GLOBEMASTER", "airlift", 53.0, 51.8), "C5M": ("C-5M GALAXY", "airlift", 75.3, 67.9),
    "CRJ2": ("CRJ-200", "regional", 26.8, 21.2), "CRJ7": ("CRJ-700", "regional", 32.3, 23.2),
    "CRJ9": ("CRJ-900", "regional", 36.2, 24.9), "E135": ("EMBRAER 135", "regional", 26.3, 20.0),
    "E145": ("EMBRAER 145", "regional", 29.9, 20.0), "E45X": ("EMBRAER 145XR", "regional", 29.9, 21.0),
    "MD11": ("MD-11", "wide", 61.6, 51.7), "MD83": ("MD-83", "regional", 45.0, 32.9),
    "C25A": ("CITATION CJ2", "bizjet", 14.5, 15.2), "C25B": ("CITATION CJ3", "bizjet", 15.6, 16.3),
    "C56X": ("CITATION EXCEL", "bizjet", 16.0, 17.2), "C68A": ("CITATION LATITUDE", "bizjet", 19.0, 22.0),
    "C700": ("CITATION LONGITUDE", "bizjet", 22.3, 21.0), "C750": ("CITATION X", "bizjet", 22.0, 19.5),
    "CL30": ("CHALLENGER 300", "bizjet", 20.9, 19.5), "CL35": ("CHALLENGER 350", "bizjet", 20.9, 21.0),
    "CL60": ("CHALLENGER 600", "bizjet", 20.9, 19.6), "GLF4": ("GULFSTREAM IV", "bizjet", 26.9, 23.7),
    "GLF5": ("GULFSTREAM V", "bizjet", 29.4, 28.5), "GLF6": ("GULFSTREAM G650", "bizjet", 30.4, 30.4),
    "GLEX": ("GLOBAL EXPRESS", "bizjet", 30.3, 28.7), "E55P": ("PHENOM 300", "bizjet", 15.6, 15.9),
    "E50P": ("PHENOM 100", "bizjet", 12.8, 12.3), "LJ45": ("LEARJET 45", "bizjet", 17.6, 14.6),
    "H25B": ("HAWKER 800", "bizjet", 15.6, 15.7), "F2TH": ("FALCON 2000", "bizjet", 20.2, 21.4),
    "AT72": ("ATR 72", "turbo", 27.2, 27.1), "AT76": ("ATR 72-600", "turbo", 27.2, 27.1),
    "DH8D": ("DASH 8-400", "turbo", 32.8, 28.4), "SF34": ("SAAB 340", "kingair", 19.7, 21.4),
    "C130": ("C-130 HERCULES", "hercules", 29.8, 40.4), "C30J": ("C-130J HERCULES", "hercules", 29.8, 40.4),
    "BE20": ("KING AIR 200", "kingair", 13.3, 16.6), "B350": ("KING AIR 350", "kingair", 14.2, 17.7),
    "C172": ("CESSNA 172", "single", 8.3, 11.0), "C182": ("CESSNA 182", "single", 8.8, 11.0),
    "C152": ("CESSNA 152", "single", 7.3, 10.2), "C150": ("CESSNA 150", "single", 7.3, 10.2),
    "C206": ("CESSNA 206", "single", 8.6, 11.0), "C208": ("CESSNA CARAVAN", "single", 12.7, 15.9),
    "P28A": ("PIPER CHEROKEE", "lowwing", 7.2, 10.7), "SR20": ("CIRRUS SR20", "lowwing", 7.9, 11.7),
    "SR22": ("CIRRUS SR22", "lowwing", 7.9, 11.7), "S22T": ("CIRRUS SR22T", "lowwing", 7.9, 11.7),
    "BE36": ("BONANZA A36", "lowwing", 8.4, 10.2), "DA40": ("DIAMOND DA40", "lowwing", 8.1, 11.9),
    "M20P": ("MOONEY M20", "lowwing", 7.5, 10.7), "PC12": ("PILATUS PC-12", "pc12", 14.4, 16.3),
    "TBM9": ("TBM 900", "lowwing", 10.7, 12.8), "F16": ("F-16 FALCON", "fighter", 15.0, 9.4),
    "F15": ("F-15 EAGLE", "fighter", 19.4, 13.0), "F35": ("F-35 LIGHTNING", "fighter", 15.7, 10.7),
    "F18S": ("F/A-18 HORNET", "fighter", 18.3, 13.6), "A10": ("A-10 WARTHOG", "attack", 16.3, 17.5),
    "H60": ("UH-60 BLACK HAWK", "heli", 15.4, 16.4), "EC35": ("AIRBUS H135", "heli", 10.2, 10.2),
    "EC45": ("AIRBUS H145", "heli", 10.2, 11.0), "EC30": ("AIRBUS H130", "heli", 10.7, 10.7),
    "AS50": ("AIRBUS H125", "heli", 10.9, 10.7), "B06": ("BELL 206", "heli", 9.5, 10.2),
    "B407": ("BELL 407", "heli", 10.6, 10.7), "B429": ("BELL 429", "heli", 11.7, 11.0),
    "A139": ("LEONARDO AW139", "heli", 13.8, 13.8), "R44": ("ROBINSON R44", "heli", 9.0, 10.1),
    "R22": ("ROBINSON R22", "heli", 6.3, 7.7),
}

# For types not listed above: the size class every plane broadcasts.
CLASSES = {"A1": ("single", 8, 11), "A2": ("bizjet", 17, 17), "A3": ("narrow", 39, 36), "A4": ("narrow", 47, 38),
           "A5": ("wide", 63, 60), "A6": ("fighter", 16, 11), "A7": ("heli", 12, 12)}


def describe(code, category=""):
    """(name or "", shape, length, span, whether the size is this type's own)"""
    if code in TYPES:
        return (*TYPES[code], True)
    shape, length, span = CLASSES.get(category, ("narrow", 38, 36))
    return "", shape, length, span, False


def _tube(xs, rs, zs, sides=12, tall=1.0, y=0.0):
    a = np.linspace(0, 2 * math.pi, sides, endpoint=False) + math.pi / sides
    rings = np.array([np.stack([np.full(sides, x), y + r * np.cos(a), z + r * tall * np.sin(a)], 1)
                      for x, r, z in zip(xs, rs, zs, strict=True)])
    nxt = np.roll(rings, -1, axis=1)
    return np.stack([rings[:-1], nxt[:-1], nxt[1:], rings[1:]], 2).reshape(-1, 4, 3)


def _engine(x, y, z, d, long):
    """A jet engine, with its ends closed so the front reads as a fan."""
    return _tube([x, x, x - long * .12, x - long * .55, x - long, x - long],
                 [d * .06, d * .43, d * .5, d * .47, d * .28, d * .04], [z] * 6, 10, 1, y)


def _panel(p0, c0, p1, c1, spans, chords):
    """A flat surface from root to tip. p is the front edge, c the depth."""
    p0, p1 = np.array(p0, float), np.array(p1, float)

    def at(s, c):
        return p0 + (p1 - p0) * s - np.array([(c0 + (c1 - c0) * s) * c, 0, 0])
    s = np.linspace(0, 1, spans + 1)
    return np.array([[at(s[i], chords[j]), at(s[i + 1], chords[j]), at(s[i + 1], chords[j + 1]), at(s[i], chords[j + 1])]
                     for i in range(spans) for j in range(len(chords) - 1)])


def _tan(degrees):
    return math.tan(math.radians(degrees))


class Model:
    """parts: [(faces, is it a closed tube)]. discs: propellers and rotors."""

    def __init__(self, shape, length, span):
        s = SHAPES[shape]
        self.length, self.span = length, span
        self.reach = max(length, span)
        self.parts, self.discs = [], []
        self.nose = np.array([length / 2, 0, 0])
        r = s["d"] * length / 2
        if s.get("heli"):
            self._heli(length, span, r)
        else:
            self._plane(s, length, span, r)

    def _heli(self, length, span, r):
        f = np.array([0, .03, .08, .16, .26, .38, .47, .55, .62, .8, .95])
        width = np.array([.1, .45, .72, .95, 1, 1, .92, .62, .38, .28, .2]) * r
        z = np.array([-.35, -.25, -.15, -.05, 0, 0, .05, .2, .35, .42, .5]) * r
        self.parts.append((_tube(length / 2 - f * length, width, z, 10, 1.05), True))
        self.parts.append((_panel((-length * .42, 0, .5 * r), length * .12,
                                  (-length * .49, 0, 2.2 * r), length * .08, 2, [0, .5, 1]), False))
        for side in (1, -1):
            self.parts.append((_panel((-length * .43, side * .1, .2 * r), length * .08,
                                      (-length * .43, side * 1.8 * r, .2 * r), length * .07, 2, [0, 1]), False))
        self.discs = [((length * .06, 0, 1.6 * r), span / 2, "z", 4), ((-length * .485, .25 * r, 2 * r), span * .1, "y", 4)]
        self.tip = np.array([length * .06, span / 2, 1.6 * r])

    def _plane(self, s, length, span, r):
        ga = s.get("ga")
        if ga:
            f = np.array([0, .05, .14, .22, .3, .42, .52, .64, .78, .9, 1])
            rs = r * np.array([.55, .72, .8, .86, 1, 1, .92, .68, .46, .3, .16])
            zs = r * np.array([-.1, -.1, -.1, -.05, .05, .05, .05, .1, .16, .22, .28])
        else:
            f = np.array([0, .012, .035, .07, .115, .19, .27, .35, .43, .51, .59, .67, .745, .82, .895, .96, 1])
            sharp = .30 if s.get("fighter") else .115
            nose = np.maximum(.06, (1 - ((sharp - np.minimum(f, sharp)) / sharp) ** 2) ** (.8 if s.get("fighter") else .62))
            tail = 1 - .9 * (np.maximum(f - .64, 0) / .36) ** 1.35
            if s.get("fighter"):
                tail = 1 - .35 * np.maximum(f - .8, 0) / .2
            rs = r * np.minimum(nose, tail)
            zs = np.where(f < .3, -(r - rs) * .32, 0 if s.get("fighter") else (r - rs) * .72)
        self.parts.append((_tube(length / 2 - f * length, rs, zs, 12, 1.15 if ga else 1.08), True))
        if s.get("hump"):
            k = np.array([.03, .06, .11, .2, .29, .37])
            self.parts.append((_tube(length / 2 - k * length, r * np.array([.1, .46, .62, .66, .6, .35]),
                                     r * np.array([.3, .55, .72, .76, .74, .62]), 10), True))
        self._wings(s, length, span, r, ga)
        self._tail(s, length, span, r, ga, zs)
        if "nose" in s:
            self.discs.append(((length / 2 + .01 * length, 0, -.1 * r), length * s["nose"] / 2, "x", 3))

    def _wings(self, s, length, span, r, ga):
        half, front = span / 2, length / 2 - s["wx"] * length
        z0 = r * .98 if s.get("high") else -r * .5
        y0 = 0 if s.get("high") and ga else r * (.6 if s.get("high") else .82)
        rc, tc, sweep, rise = s["rc"] * length, s["tc"] * length, _tan(s["sw"]), _tan(s["dh"])
        chords = [0, .28, .68, 1]

        def edge(y):
            return front - (y - y0) * sweep, z0 + (y - y0) * rise
        kinked = s["sw"] > 20 and not s.get("fighter")
        for side in (1, -1):
            root = (front, side * y0, z0)
            end = half * (.93 if s.get("rake") else 1)
            ex, ez = edge(end)
            if kinked:  # airliner wings have a bend in the back edge
                ym = y0 + (half - y0) * .34
                mx, mz = edge(ym)
                wide = tc * (1.5 if s.get("rake") else 1)
                wing = np.concatenate([_panel(root, rc, (mx, side * ym, mz), rc * .58, 2, chords),
                                       _panel((mx, side * ym, mz), rc * .58, (ex, side * end, ez), wide, 4, chords)])
                self.parts.append((wing, False))
                if s.get("rake"):
                    self.parts.append((_panel((ex, side * end, ez), wide, (ex - (half - end) * 1.5, side * half, ez + .01 * span),
                                              .01 * span, 1, [0, 1]), False))
            else:
                self.parts.append((_panel(root, rc, (ex, side * end, ez), tc, 5, chords), False))
            if "wl" in s:
                h = s["wl"] * length
                self.parts.append((_panel((ex, side * end, ez), tc,
                                          (ex - h * .8, side * (end + .1 * h), ez + h), tc * .4, 1, [0, .5, 1]), False))
            for share, d, long in s.get("eng", ()):
                y, d, long = share * half, d * length, long * length
                x, z = edge(y)
                x, z = x + long * .72, z - d * .62
                self.parts.append((_engine(x, side * y, z, d, long), True))
            for share, d, long in s.get("props", ()):
                y, long = share * half, long * length
                x, z = edge(y)
                w = long * .13
                self.parts.append((_tube([x + long * .55, x + long * .4, x - long * .2, x - long * .45],
                                         [w * .5, w, w, w * .4], [z] * 4, 8, 1.2, side * y), True))
                self.discs.append(((x + long * .57, side * y, z), d * length / 2, "x", 4))
            if side == 1:
                self.tip = np.array([ex, half, ez])
        if "rear" in s:
            y, d, long = (v * length for v in s["rear"])
            for side in (1, -1):
                x = -length * .20
                self.parts.append((_engine(x, side * y, r * (.9 if s.get("twin") else .35), d, long), True))

    def _tail(self, s, length, span, r, ga, zs):
        high = s.get("ttail")
        out = span * (.155 if ga else .17)
        fin = length * (.16 if ga else .148)
        lean = .3 if s["sw"] < 10 else 1.02
        z0 = r * (.35 if ga else .7)
        pair = s.get("twin") or s.get("fighter") and length > 17
        tz = z0 + fin * .96 if high else zs[-3] + r * .2
        tx = -length * .395 - (fin * lean * .5 if high else 0)
        for side in (1, -1):
            self.parts.append((_panel((tx, side * .1 * r, tz), length * (.13 if s.get("fighter") else .085),
                                      (tx - out * _tan(max(s["sw"], 4) + 3), side * out, tz + out * (0 if high else .08)),
                                      length * .036, 2, [0, .5, 1]), False))
        for y in ((out * .95, -out * .95) if s.get("twin") else (r, -r) if pair else (0,)):
            self.parts.append((_panel((-length * .345, y, z0 if not s.get("twin") else tz - fin * .25), length * .14,
                                      (-length * .345 - fin * lean, y * 1.05, z0 + fin), length * .055, 3, [0, .35, .7, 1]), False))


def view(yaw, pitch):
    """Camera directions: right, up, toward the viewer."""
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    return np.array([[cy, sy, 0], [-sy * sp, cy * sp, cp], [sy * cp, -cy * cp, sp]])


_models = {}


def model(shape, length, span):
    key = (shape, length, span)
    if key not in _models:
        if len(_models) > 40:
            _models.clear()
        _models[key] = Model(*key)
    return _models[key]


_AXES = {"x": ((0, 1, 0), (0, 0, 1)), "y": ((1, 0, 0), (0, 0, 1)), "z": ((1, 0, 0), (0, 1, 0))}


def draw(pen, m, cx, cy, size, yaw, pitch=.36, shown=1.0, spin=0.0):
    """Draw with hidden lines removed. shown 0..1 plots it from nose to tail.

    Returns a function that turns a point on the plane into a point on the screen.
    """
    scale, cam, c = size / m.reach, view(yaw, pitch), pen.c

    def flat(points):
        return cx + (points @ cam[0]) * scale, cy - (points @ cam[1]) * scale

    front = m.length / 2 - shown * m.length * 1.02
    parts = []
    for faces, closed in m.parts:
        if shown < 1:
            faces = faces[faces[:, :, 0].mean(1) > front]
        if closed and len(faces):  # drop the far side of tubes: it's hidden anyway
            normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 3] - faces[:, 0])
            faces = faces[normal @ cam[2] < 0]
        if len(faces):
            parts.append((float((faces @ cam[2]).mean()), faces))
    for depth, faces in sorted(parts, key=lambda p: p[0]):
        near = max(0, min(1, depth / m.reach + .5))
        x, y = flat(faces)
        for fx, fy in zip(x.tolist(), y.tolist(), strict=True):
            c.move_to(fx[0], fy[0])
            c.line_to(fx[1], fy[1])
            c.line_to(fx[2], fy[2])
            c.line_to(fx[3], fy[3])
            c.close_path()
        pen.lit(.62 + .5 * near)  # bright outline first, then black faces with faint lines
        c.set_line_width(2.5)
        c.stroke_preserve()
        c.set_source_rgb(0, 0, 0)
        c.fill_preserve()
        pen.lit(.22 + .24 * near)
        c.set_line_width(.7)
        c.stroke()
    if shown >= 1:
        turn = np.linspace(0, 2 * math.pi, 33)
        for center, radius, axis, blades in m.discs:
            u, v = (np.array(a, float) for a in _AXES[axis])
            ring = np.array(center) + radius * (np.outer(np.cos(turn), u) + np.outer(np.sin(turn), v))
            pen.line(list(zip(*flat(ring), strict=True)), .42, .9)
            hub = flat(np.array(center, float))
            for b in range(blades):
                a = spin + 2 * math.pi * b / blades
                pen.line([hub, flat(np.array(center) + radius * (u * math.cos(a) + v * math.sin(a)))], .9, 1.3)
    return lambda point: flat(np.asarray(point, float))
