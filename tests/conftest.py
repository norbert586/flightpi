import json
import os
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

HOME = {"HomeWiFi": {"password": "secret123", "signal": 78, "security": "WPA2"},
        "Odd: Name\\": {"password": "secret456", "signal": 40, "security": "WPA2 WPA3"},
        "Cafe": {"password": "", "signal": 22, "security": ""}}


class Radio:
    """Reads and changes the pretend WiFi."""

    def __init__(self, path):
        self.path = path
        self.put(air=HOME, profiles={}, active=None)

    def get(self):
        return json.loads(self.path.read_text())

    def put(self, **changes):
        state = self.get() if self.path.exists() else {}
        temp = self.path.with_suffix(".edit")
        temp.write_text(json.dumps({**state, **changes}))
        os.replace(temp, self.path)

    def save_network(self, ssid, psk, uuid="11111111-1111-1111-1111-111111111111"):
        profiles = self.get()["profiles"]
        profiles[uuid] = {"name": ssid, "ssid": ssid, "psk": psk, "mode": "infrastructure", "used": 1}
        self.put(profiles=profiles)

    def names(self):
        return sorted(p["name"] for p in self.get()["profiles"].values())

    def on(self):
        state = self.get()
        return state["profiles"][state["active"]]["ssid"] if state["active"] else None


@pytest.fixture
def radio(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    shutil.copy(HERE / "fake_nmcli.py", folder / "nmcli")
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_WIFI", str(tmp_path / "wifi.json"))
    return Radio(tmp_path / "wifi.json")


@pytest.fixture
def services():
    from fake_services import Services
    s = Services()
    yield s
    s.server.shutdown()


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()
