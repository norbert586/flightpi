"""Settings kept in one JSON file, written so a power cut can't leave half a file."""

import json
import os
import threading
from pathlib import Path


def _number(low, high):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("must be a number")
        if not low <= value <= high:  # also rejects NaN
            raise ValueError(f"must be between {low} and {high}")
        return value
    return check


def _optional(check):
    return lambda value: None if value is None else check(value)


def _clock(value):
    hours, minutes = str(value).split(":")
    if not (0 <= int(hours) <= 23 and 0 <= int(minutes) <= 59):
        raise ValueError("must be a time like 23:00")
    return f"{int(hours):02d}:{int(minutes):02d}"


# name: (default, check)
FIELDS = {
    "brightness": (80, _number(10, 100)),
    "night_brightness": (10, _number(1, 100)),
    "night_start": ("23:00", _clock),
    "night_end": ("07:00", _clock),
    "lat": (None, _optional(_number(-90, 90))),
    "lon": (None, _optional(_number(-180, 180))),
    "radius_nm": (50, _number(1, 250)),
}


def write_atomic(path, text):
    """Write to a temp file, force it to the card, then swap it into place."""
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


class Settings:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._values = {name: default for name, (default, _) in FIELDS.items()}
        try:
            stored = json.loads(self.path.read_text())
        except (OSError, ValueError):
            stored = {}
        if isinstance(stored, dict):
            for name, value in stored.items():
                try:  # one bad value falls back to its default, not the whole file
                    self._values[name] = FIELDS[name][1](value)
                except (KeyError, ValueError, TypeError):
                    pass

    def __getitem__(self, name):
        with self._lock:
            return self._values[name]

    def all(self):
        with self._lock:
            return dict(self._values)

    def update(self, changes):
        """Check every change first, then save them together."""
        checked = {}
        for name, value in changes.items():
            if name not in FIELDS:
                raise ValueError(f"Unknown setting: {name}")
            try:
                checked[name] = FIELDS[name][1](value)
            except (ValueError, TypeError) as error:
                raise ValueError(f"{name} {error}") from None
        with self._lock:
            merged = {**self._values, **checked}
            write_atomic(self.path, json.dumps(merged, indent=2))
            self._values = merged
