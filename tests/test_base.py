import hashlib
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest
from PIL import Image

from pibase import draw, report, screen
from pibase.pin import Pin
from pibase.settings import Settings
from pibase.updates import UpdateError, Updates

REPO = Path(__file__).resolve().parent.parent


# ---------- settings ----------

def test_settings_save_and_reload(tmp_path):
    Settings(tmp_path / "s.json").update({"brightness": 35, "lat": 41.9})
    assert Settings(tmp_path / "s.json")["brightness"] == 35


@pytest.mark.parametrize("bad", [{"brightness": 0}, {"lat": 91}, {"lon": "x"}, {"lat": True},
                                 {"nope": 1}, {"night_start": "25:00"}, {"lat": float("nan")}])
def test_bad_settings_change_nothing(tmp_path, bad):
    s = Settings(tmp_path / "s.json")
    with pytest.raises(ValueError):
        s.update({"brightness": 50, **bad})
    assert s["brightness"] == 80


@pytest.mark.parametrize("text", ["", "{", "[]", '{"brightness": "x", "lat": 10, "zzz": 1}'])
def test_damaged_settings_file_still_starts(tmp_path, text):
    (tmp_path / "s.json").write_text(text)
    assert Settings(tmp_path / "s.json")["brightness"] == 80


# ---------- PIN ----------

def test_pin(clock):
    p = Pin(now=clock)
    p.show()
    code = p.visible()
    with pytest.raises(PermissionError):
        p.check("x")
    token = p.check(code)
    assert p.allows(token) and not p.allows("other") and not p.allows(None)
    assert p.visible() is None
    clock.t += 1801
    assert not p.allows(token)


def test_pin_guessing_is_stopped(clock):
    p = Pin(now=clock)
    p.show()
    code = p.visible()
    for _ in range(5):
        with pytest.raises(PermissionError):
            p.check("nope")
    p.show()
    with pytest.raises(PermissionError, match="Too many"):
        p.check(code)


# ---------- screen ----------

def test_screen_sends_the_same_bytes_as_waveshares_driver(monkeypatch):
    sent, level = [], {}

    class Pretend:
        def __init__(self, pin=None, *_, **__):
            self.pin = pin

        def on(self):
            level[self.pin] = 1

        def off(self):
            level[self.pin] = 0

        def writebytes(self, data):
            sent.append((level.get(25, 0), bytes(data)))

        writebytes2 = writebytes
        value = 0

    monkeypatch.setitem(sys.modules, "spidev", types.SimpleNamespace(SpiDev=Pretend))
    monkeypatch.setitem(sys.modules, "gpiozero", types.SimpleNamespace(DigitalOutputDevice=Pretend, PWMOutputDevice=Pretend))
    monkeypatch.setattr(screen.time, "sleep", lambda s: None)
    g = Image.radial_gradient("L").resize((320, 240))
    s = screen.Screen()
    s.show(Image.merge("RGB", (g, g.transpose(0), g.transpose(1))))
    joined = []
    for data, chunk in sent:
        if data and joined and joined[-1][0]:
            joined[-1][1].extend(chunk)
        else:
            joined.append((data, bytearray(chunk)))
    # Recorded from the driver that worked on the real screen in 2025.
    assert hashlib.sha256(b"".join(bytes([d]) + bytes(c) for d, c in joined)).hexdigest() == \
        "7246502804a0b7db6f1d5e97b95c15077baf3046900f38aa8cf173c27d517049"
    s.light(25)
    assert s._light.value == 0.25


# ---------- debug report ----------

def test_report_hides_private_things():
    text = report.clean("joined HomeWiFi pw secret123 at 42.70771 url /lat/42.71/lon/-83.03/ 192.168.1.42 "
                        "aa:bb:cc:dd:ee:ff 48 C", ["HomeWiFi", "secret123", None])
    for private in ("HomeWiFi", "secret123", "42.7", "83.0", "192.168", "aa:bb"):
        assert private not in text
    assert "48 C" in text


# ---------- updates ----------

@pytest.fixture
def github(tmp_path):
    """A pretend GitHub repo, and a FlightPi install pointing at it."""
    origin, root, state = tmp_path / "origin", tmp_path / "root", tmp_path / "state"
    (origin / "pibase").mkdir(parents=True)
    root.mkdir()
    state.mkdir()

    def git(folder, *args):
        return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def publish(code):
        (origin / "pibase" / "__init__.py").write_text("")
        (origin / "pibase" / "__main__.py").write_text(code)
        git(origin, "add", "-A")
        git(origin, "commit", "-q", "--allow-empty", "-m", "x")
        return git(origin, "rev-parse", "HEAD")

    git(origin, "init", "-q", "-b", "main")
    publish("print('ok')")
    git(root, "init", "-q", "--bare", "repo")
    git(root / "repo", "remote", "add", "origin", str(origin))
    up = Updates(root, state, "main")
    assert up.update()
    up.confirm()
    return types.SimpleNamespace(up=up, publish=publish, root=root, state=state,
                                 now=lambda: (root / "current").resolve().name)


def start(g):
    """What systemd does before each start."""
    return subprocess.run([sys.executable, str(REPO / "deploy/preflight.py"), str(g.root), str(g.state)],
                          check=True, capture_output=True, text=True).stdout


def test_update_and_go_back(github):
    old = github.now()
    assert not github.up.update()  # nothing new
    new = github.publish("print('ok')  # v2")
    assert github.up.update() and github.now() == new
    github.up.roll_back()
    assert github.now() == old


def test_version_shown_is_the_one_running(github):
    running = Updates(github.root, github.state, "main")
    before = running.version()
    new = github.publish("print('ok')  # v2")
    running.update()
    assert running.version() == before and Updates(github.root, github.state, "main").version() == new[:7]


def test_update_that_fails_its_check_changes_nothing(github):
    old = github.now()
    github.publish("raise SystemExit('broken')")
    with pytest.raises(UpdateError):
        github.up.update()
    assert github.now() == old and len(list((github.root / "releases").iterdir())) == 1


def test_update_that_keeps_crashing_is_undone(github):
    old = github.now()
    new = github.publish("print('passes the check, crashes later')")
    github.up.update()
    for _ in range(3):
        start(github)
        assert github.now() == new
    assert "back to" in start(github)
    assert github.now() == old and "went back" in github.up.take_notice() and github.up.take_notice() == ""
    start(github)
    assert github.now() == old


def test_good_update_is_kept(github):
    new = github.publish("print('ok')  # v2")
    github.up.update()
    start(github)
    github.up.confirm()
    for _ in range(9):
        start(github)
    assert github.now() == new


@pytest.mark.parametrize("text", ["", "{", '{"starts": "x"}', "[]"])
def test_preflight_survives_a_damaged_note(github, text):
    github.publish("print('ok')  # v2")
    github.up.update()
    (github.state / "update-pending.json").write_text(text)
    start(github)
    assert (github.root / "current").exists()


def test_no_internet_during_update(github):
    old = github.now()
    subprocess.run(["git", "-C", str(github.root / "repo"), "remote", "set-url", "origin", "/nowhere"], check=True)
    with pytest.raises(UpdateError):
        github.up.update()
    assert github.now() == old


def test_notes_are_valid_json(github):
    github.publish("print('ok')  # v2")
    github.up.update()
    assert json.loads((github.state / "update-pending.json").read_text())["starts"] == 0


# ---------- shared screens ----------

def test_wifi_code_can_be_scanned():
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    picture = draw.setup("FlightPi-Setup", "k7mq2xhd", "10.42.0.1", "Couldn't join. Check the password.")
    big = np.array(picture.resize((960, 720)))
    assert cv2.QRCodeDetector().detectAndDecode(big[:, :, ::-1].copy())[0] == "WIFI:T:WPA;S:FlightPi-Setup;P:k7mq2xhd;;"


def test_shared_screens_fit():
    for picture in (draw.pin("0000", "x"), draw.message("A title that is much too long for this", "words " * 60, True),
                    draw.message("", ""), draw.starting([("X" * 50, "Y" * 50)] * 30), draw.setup("N" * 32, "p" * 63, "10.42.0.1", "words " * 60)):
        assert picture.size == (320, 240)
