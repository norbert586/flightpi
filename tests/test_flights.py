import logging
import os
import time
import types
from datetime import datetime, timedelta, timezone

import pytest

from apps.flights import App, feed, fields_near, lookup, planes, screens
from apps.flights.history import History
from pibase.settings import Settings

HERE = (42.217, -83.355, 50)


@pytest.fixture(autouse=True)
def pretend(services, monkeypatch):
    monkeypatch.setattr(feed, "FI", services.url + "/fi")
    monkeypatch.setattr(feed, "LOL", services.url + "/lol")
    monkeypatch.setattr(lookup, "ADSBDB", services.url + "/db")


def test_closest_plane(services):
    far = dict(services.planes[0], hex="b", lat=42.6)
    ground = dict(services.planes[0], hex="c", lat=42.217, lon=-83.355, alt_baro="ground")
    old = dict(services.planes[0], hex="d", lat=42.22, seen_pos=300)
    services.planes = [far, ground, old, *services.planes]
    planes, wait = feed.Feed().poll(*HERE)
    assert [p["hex"] for p in planes] == ["A4B1C2", "B"] and wait == 10
    assert planes[0]["callsign"] == "DAL1234" and 5 < planes[0]["miles"] < 8


@pytest.mark.parametrize("mode,text", [("limit", "limit reached"), ("broken", "500"), ("garbage", "unreadable")])
def test_problems_are_named_not_hidden(services, mode, text):
    services.mode = mode
    f = feed.Feed()
    planes, _ = f.poll(*HERE)
    assert planes is None and text in f.error


def test_odd_data_is_skipped(services):
    services.mode = "odd"
    assert feed.Feed().poll(*HERE)[0] == []


def test_location_never_in_errors_or_logs_and_is_rounded(services, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    f = feed.Feed()
    f.poll(42.21734, -83.35521, 50)
    assert services.calls[-1] == "/fi/v3/lat/42.22/lon/-83.36/dist/51"
    monkeypatch.setattr(feed, "FI", "http://127.0.0.1:1")
    f.poll(42.21734, -83.35521, 50)
    ours = " ".join(r.getMessage() for r in caplog.records if r.name == "feed")
    assert "reach" in f.error and "42.2" not in f.error + ours


def test_a_whole_day_of_outage_stays_under_the_limits(services, clock):
    """The old version asked 7,200 times a day. Count a full day with the main source down."""
    services.mode, services.backup_mode = "limit", "ok"
    f, end = feed.Feed(now=clock), clock.t + 86400
    while clock.t < end:
        clock.t += f.poll(*HERE)[1]
    backup = sum(c.startswith("/lol") for c in services.calls)
    assert backup <= 480 and len(services.calls) - backup < 500


def test_waits_as_long_as_the_service_asks(monkeypatch):
    def limited(_):
        raise feed.FeedError("limit", 1800)
    monkeypatch.setattr(feed, "fetch", limited)
    assert feed.Feed().poll(*HERE)[1] == 1800


def test_does_not_flip_between_two_planes():
    a, b = {"hex": "A", "miles": 10}, {"hex": "B", "miles": 9}
    assert feed.pick([b, a], a) is a
    b["miles"] = 7
    assert feed.pick([b, a], a) is b
    assert feed.pick([b], a) is b and feed.pick([], a) is None


def test_details(services):
    plane = feed.Feed().poll(*HERE)[0][0]
    info = lookup.Lookup().details(plane)
    assert info["model"] == "Airbus A321 211" and info["airline"] == "Delta Air Lines"
    assert info["from"]["code"] == "DTW" and info["to"]["city"] == "Los Angeles"
    assert info["done"] == pytest.approx(.02, abs=.03) and 1900 < info["togo"] < 2100


def test_a_route_that_makes_no_sense_is_not_shown(services):
    """A plane over Detroit can't be flying Los Angeles to Seattle."""
    detroit = {"lat": 42.3, "lon": -83.4}
    lax, sea = {"lat": 33.94, "lon": -118.4}, {"lat": 47.45, "lon": -122.3}
    with pytest.raises(ValueError):
        lookup.progress(detroit, lax, sea)
    ams, chi = {"lat": 52.3, "lon": 4.76}, {"lat": 41.98, "lon": -87.9}
    done, togo = lookup.progress(detroit, ams, chi)
    assert .9 < done < .97 and 200 < togo < 260
    assert lookup.progress(detroit, {"lat": None, "lon": 1}, chi) == (None, None)


def test_details_when_everything_is_down(monkeypatch):
    monkeypatch.setattr(lookup, "ADSBDB", "http://127.0.0.1:1")
    info = lookup.Lookup().details({"hex": "ABC123", "callsign": "../../etc", "lat": 42, "lon": -83})
    assert info["model"] == "" and info["from"] is None


def test_lookups_are_remembered(services):
    look, plane = lookup.Lookup(), {"hex": "A4B1C2", "callsign": "NOROUTE", "lat": 42, "lon": -83}
    assert look.details(plane)["from"] is None
    before = len(services.calls)
    look.details(plane)
    assert len(services.calls) == before


def test_history_counts_a_visit_once(tmp_path):
    h = History(tmp_path / "h.db")
    plane = {"hex": "A", "callsign": "X1", "reg": "N1", "type": "A321", "altitude_ft": None, "miles": 3.21}
    info = {"model": "", "airline": "", "owner": "", "from": None, "to": None}
    now = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
    assert h.add(plane, info, now) and not h.add(plane, info, now + timedelta(minutes=19))
    assert h.add(plane, info, now + timedelta(minutes=60)) and h.recent(1)[0]["name"] == "X1"
    assert h.visits("A") == 2 and h.visits("B") == 0


def test_damaged_history_starts_over(tmp_path):
    (tmp_path / "h.db").write_bytes(os.urandom(8192))
    assert History(tmp_path / "h.db").recent() == []
    assert (tmp_path / "h.db.damaged").exists()


def test_backup_is_not_asked_twice_in_three_minutes(services, clock):
    services.mode = services.backup_mode = "limit"
    f = feed.Feed(now=clock)
    for _ in range(5):
        f.poll(*HERE)
        clock.t += 20
    assert sum(c.startswith("/lol") for c in services.calls) == 1


# ---------- screens ----------

def plane(**k):
    return {"hex": "A", "callsign": "KLM611", "reg": "PH-X", "type": "B789", "category": "A5", "military": False,
            "altitude_ft": 38000, "speed_kt": 488, "climb": 0, "heading": 262, "lat": 42, "lon": -83, "miles": 8,
            "bearing": 318, "age": 2, "trail": [(318, 9), (318, 8)], **k}


INFO = {"model": "", "owner": "", "airline": "", "from": None, "to": None, "done": None, "togo": None, "seen": 1}
PANEL = {"clock": "22:41:07", "rx": .1, "next": .5, "net": True, "data": True, "changed": {"miles", "altitude_ft"}}


@pytest.mark.parametrize("code", [*planes.TYPES, "ZZZZ", ""])
def test_every_type_draws(code):
    for t in (.3, 9):
        assert screens.contact(plane(type=code), INFO, t, PANEL).size == (320, 240)


@pytest.mark.parametrize("category", ["", "A1", "A7", "B4", "C1"])
def test_unlisted_types_never_claim_a_size(category):
    assert planes.describe("ZZZZ", category)[4] is False


def test_screens_cope_with_missing_and_odd_values():
    empty = plane(callsign="", reg="", hex="", type="", altitude_ft=None, speed_kt=None, climb=None, heading=None, miles=0, bearing=0)
    low = plane(altitude_ft=-75, bearing=359.99, heading=-1, callsign="W" * 12)
    route = {**INFO, "from": {"code": "MMMX", "city": "A" * 60}, "to": {"code": "X", "city": ""}, "done": 1.0, "togo": 0}
    for p in (empty, low):
        for info in (INFO, route):
            screens.contact(p, info, 8, PANEL, [low, empty], "A long warning " * 9)
            screens.contact(p, info, 0, {**PANEL, "clock": "", "next": None, "net": False, "data": False})
            screens.contact(p, info, 20, PANEL, [low])
    screens.scope([empty, low] * 20, 4, fields_near(42.7, -83), PANEL, "", 3, "w" * 99)
    screens.scope([], 4, (), PANEL)
    screens.quiet(3, PANEL, "x" * 99, [("W" * 12, "22:41")] * 20)
    screens.quiet(3, {**PANEL, "clock": ""}, "x")
    screens.fault(3, PANEL, "T" * 60, "words " * 60, [("LABEL", "V" * 60)] * 4, "10.0.0.1")
    for bearing in range(0, 360, 15):
        screens.scope([plane(bearing=bearing, miles=40)], 1, (), PANEL, "A", 3)


def test_airports_near():
    codes = [c for c, _, _ in fields_near(42.7, -83.0)]
    assert "DTW" in codes and len(codes) <= 4
    assert fields_near(0, -150) == []


@pytest.fixture
def app(tmp_path):
    core = types.SimpleNamespace(
        settings=Settings(tmp_path / "s.json"), state_dir=tmp_path, page_address="192.168.1.42",
        clock_ok=lambda: True, wifi=types.SimpleNamespace(state="online"))
    a = App(core)
    yield a
    a.stop()


def test_app_from_nothing_to_a_plane_to_trouble(app, services, monkeypatch):
    seen = []
    for name in ("contact", "scope", "quiet", "fault"):
        real = getattr(screens, name)
        monkeypatch.setattr(screens, name, lambda *a, _n=name, _r=real, **k: seen.append((_n, a)) or _r(*a, **k))

    def show(online=True):
        app.draw(datetime.now(), online)
        return seen[-1]
    assert show()[0] == "fault" and show()[1][2] == "NO LOCATION"
    app.core.settings.update({"lat": 42.217, "lon": -83.355})
    assert show(online=False)[1][2] == "NO WIFI"
    assert show()[0] == "quiet"
    app._update(42.217, -83.355, 50)
    assert show()[0] == "scope"
    app._showing = (*app._showing[:2], time.monotonic() - 10)
    assert show()[0] == "contact"
    assert app.status(True)["ok"] and app.status(True)["lastPlane"] == "DAL1234"
    services.mode = services.backup_mode = "limit"
    app._update(42.217, -83.355, 50)
    assert show()[0] == "contact" and "429" in show()[1][5]  # still up, with a warning
    app._seen_at -= 100
    assert show()[0] == "fault" and "429" in show()[1][3]
    services.mode, services.planes = "ok", []
    app._update(42.217, -83.355, 50)
    assert show()[0] == "quiet"
    assert seen[-1][1][3][0][0] == "DAL1234"


def test_the_same_plane_keeps_its_place_in_the_cycle(app):
    app._update(42.217, -83.355, 50)
    since = app._showing[2]
    app._update(42.217, -83.355, 50)
    assert app._showing[2] == since and len(app._trails["A4B1C2"]) == 2


def test_motion_is_small():
    """Once a screen has settled, only little things may move: no spinning, no sweeping."""
    from PIL import ImageChops
    calm = {**PANEL, "rx": 5, "changed": ()}
    route = {**INFO, "from": {"code": "AMS", "city": "Amsterdam"}, "to": {"code": "ORD", "city": "Chicago"}, "done": .9, "togo": 244}
    for show in (lambda t: screens.contact(plane(climb=900), route, t, calm), lambda t: screens.quiet(t, calm, "SKY CLEAR"),
                 lambda t: screens.scope([plane(), plane(hex="B", bearing=90)], t, (), calm, "A", t)):
        frames = [show(5 + i / 8) for i in range(40)]
        for a, b in zip(frames, frames[1:], strict=False):
            changed = sum(ImageChops.difference(a, b).convert("L").point(lambda v: v > 8 and 255).histogram()[255:])
            assert changed < 320 * 240 * .02


def test_letters_the_font_lacks_still_print():
    from pibase.ink import Pen
    p = Pen()
    p.put(0, 0, "Ștefan Łódź 東京 🛩")
    assert p.image().getbbox()
