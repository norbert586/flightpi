import logging
import os
import time
import types
from datetime import datetime, timedelta, timezone

import pytest

from apps.flights import App, airports_near, feed, lookup, place, planes, screens
from apps.flights.history import History
from pibase import ink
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
            "bearing": 318, **k}


INFO = {"model": "", "owner": "", "airline": "", "from": None, "to": None, "done": None, "togo": None}
ROUTE = {**INFO, "from": {"code": "AMS", "city": "Amsterdam"}, "to": {"code": "ORD", "city": "Chicago"}, "done": .93, "togo": 244}
DETROIT, NOWHERE = (42.216, -83.355, ()), (None, None, ())
VALUES, TOP = (201, 70, 312, 232), (147, 9, 311, 45)  # the three windows on the right, and the right of the top one


def byte(color):
    return tuple(round(v * 255) for v in ink.rgb(color))


def count(picture, color, area=(0, 0, 320, 240)):
    """How many pixels are exactly this color."""
    return {c: n for n, c in picture.crop(area).getcolors(99999)}.get(byte(color), 0)


@pytest.mark.parametrize("code", [*planes.TYPES, "ZZZZ", ""])
def test_every_type_has_a_name_that_fits(code):
    shown = screens._model(plane(type=code), INFO, 78)
    assert shown and "…" not in shown and ink.width(shown, 11, "label", .2) <= 78


def test_a_shortened_name_still_makes_sense():
    def short(code, room=70, model=""):
        return screens._model(plane(type=code), {**INFO, "model": model}, room)
    assert short("B789", 147) == "BOEING 787-9" and short("B77W") == "777-300ER"
    assert short("C68A") == "CITATION" and short("C17") == "C-17"  # not "LATITUDE"
    assert short("ZZZZ", 80, "Cessna 525B Citation CJ3") == "525B CITATION"


@pytest.mark.parametrize("category", ["", "A1", "A7", "B4", "C1"])
def test_unlisted_types_never_claim_a_size(category):
    assert planes.describe("ZZZZ", category)[4] is False


def test_screens_cope_with_missing_and_odd_values():
    empty = plane(callsign="", reg="", hex="", type="", altitude_ft=None, speed_kt=None, climb=None, heading=None, miles=0, bearing=0)
    odd = plane(altitude_ft=-75, bearing=359.99, heading=-1, callsign="W" * 12, miles=56, type="", military=True)
    route = {**INFO, "from": {"code": "MMMX", "city": ""}, "to": {"code": "WWWW", "city": ""}, "done": 1.0, "togo": 12345}
    owned = {**INFO, "owner": "THE LONGEST COMPANY NAME IN THE WORLD " * 3, "model": "Some Very Long Model Name " * 3}
    for here in (DETROIT, NOWHERE, (0, 0, (("WWWW", 90, 30),)), (89.9, 179.9, ())):
        for p in (empty, odd):
            for info in (INFO, route, {**route, "done": 0, "togo": None}, {**route, "done": None}, owned):
                assert screens.tracking(here, p, info, [odd, empty] * 12, "NO DATA").size == (320, 240)
        screens.clear(here)
        screens.clear(here, "W" * 12, "22:41")
        screens.notice(here, "T" * 60, "words " * 60, "V" * 60)
        for wait in (None, 0, 24, 3600):
            screens.no_data(here, wait)


def test_words_never_leave_their_windows():
    """The panel between the windows stays bare, whatever goes in them."""
    wide = {**INFO, "from": {"code": "WWWW", "city": ""}, "to": {"code": "WWWW", "city": ""}, "done": .5, "togo": 12345}
    crowd = [plane(bearing=b, miles=m) for b in range(0, 360, 20) for m in (1, 20, 37)]
    calm = screens.clear(DETROIT)
    for picture in (screens.tracking(DETROIT, plane(callsign="W" * 12, altitude_ft=99999, miles=56.7, speed_kt=9999), wide, crowd, "NO DATA"),
                    screens.notice(DETROIT, "W" * 40, "W" * 90, "W" * 90)):
        for gap in ((0, 0, 320, 7), (0, 47, 320, 53), (0, 0, 7, 240), (313, 0, 320, 240), (192, 47, 200, 240), (0, 233, 320, 240)):
            assert picture.crop(gap).tobytes() == calm.crop(gap).tobytes()


def test_green_only_means_live():
    live = screens.tracking(DETROIT, plane(), ROUTE, [plane(bearing=90)])
    old = screens.tracking(DETROIT, plane(), ROUTE, [plane(bearing=90)], "NO DATA")
    assert count(live, ink.LIVE, VALUES) > 200 and count(live, ink.TROUBLE) == 0
    assert count(old, ink.LIVE) == 0 and count(old, ink.TROUBLE, TOP) > 5
    assert count(screens.clear(DETROIT, "KLM611", "21:58"), ink.TROUBLE) == 0
    assert count(screens.no_data(DETROIT, 24), ink.TROUBLE) > 200


def test_planes_go_in_the_right_place():
    for bearing, (dx, dy) in ((0, (0, -1)), (90, (1, 0)), (180, (0, 1)), (270, (-1, 0))):
        x, y = screens.spot(plane(bearing=bearing, miles=20))
        assert (x - 99.5, y - 142.5) == pytest.approx((dx * 36, dy * 36), abs=.01)
    x, y = screens.spot(plane(bearing=90, miles=56))  # farther than the map reaches
    assert (x, y) == pytest.approx((99.5 + 72, 142.5))


def test_the_map_is_of_the_right_place():
    detroit = screens.clear(DETROIT)

    def wet(lat, lon):
        x, y = 99.5 + (lon + 83.355) * 69.094 * .7407 * 1.8, 142.5 - (lat - 42.216) * 69.094 * 1.8
        return detroit.getpixel((round(x), round(y))) == byte(screens.WATER)
    assert wet(41.9, -83.1) and wet(42.45, -82.7)            # Lake Erie, Lake St. Clair
    assert not wet(42.28, -83.74) and not wet(42.33, -83.2)  # Ann Arbor, Dearborn
    assert count(screens.clear(NOWHERE), screens.WATER) == 0


def test_where_the_map_was_cut_is_not_drawn_as_a_shore():
    """The map data stops at 43.25 north, in the middle of Lake Huron."""
    p = ink.Pen()
    screens._map(p, 43.2, -82.2)
    row = round(142.5 - (43.2495 - 43.2) * 69.094 * 1.8)
    assert count(p.image(), screens.WATER) > 500
    assert count(p.image(), screens.SHORE, (70, row - 1, 120, row + 2)) == 0


def test_places_without_a_map_get_airports():
    assert place(42.7, -83.0)[2] == () and place(None, None) == NOWHERE
    chicago = place(41.88, -87.63)
    assert "ORD" in [code for code, _, _ in chicago[2]] and len(chicago[2]) <= 4
    assert all(miles < screens.REACH for _, _, miles in chicago[2])
    assert airports_near(0, -150) == ()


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
    for name in ("tracking", "clear", "notice", "no_data"):
        real = getattr(screens, name)
        monkeypatch.setattr(screens, name, lambda *a, _n=name, _r=real: seen.append((_n, a)) or _r(*a))

    def show(online=True):
        assert app.draw(datetime.now(), online).size == (320, 240)
        return seen[-1]
    assert show()[0] == "notice" and show()[1][1] == "NO LOCATION"
    app.core.settings.update({"lat": 42.217, "lon": -83.355})
    assert show(online=False)[1][1] == "NO WIFI"
    assert show()[1][1:4] == ("WAITING", "SETTINGS PAGE", "192.168.1.42")
    app._update(42.217, -83.355, 50)
    assert show()[0] == "tracking" and show()[1][1]["callsign"] == "DAL1234" and show()[1][4] == ""
    assert app.status(True)["ok"] and app.status(True)["lastPlane"] == "DAL1234"
    services.mode = services.backup_mode = "limit"
    app._update(42.217, -83.355, 50)
    assert show()[0] == "tracking" and show()[1][4] == "NO DATA"  # still up, marked as old
    assert show(online=False)[1][4] == "NO WIFI"
    app._seen_at -= 100
    app._asked = (time.monotonic(), 24)
    assert show()[0] == "no_data" and show()[1][1] in (23, 24)
    assert "429" in app.status(True)["error"]
    services.mode, services.planes = "ok", []
    app._update(42.217, -83.355, 50)
    assert show()[0] == "clear" and show()[1][1] == "DAL1234"


def test_nothing_moves_until_the_data_does(app, services):
    app.core.settings.update({"lat": 42.217, "lon": -83.355})
    app._update(42.217, -83.355, 50)
    first = app.draw(datetime(2026, 1, 1, 12, 0, 0), True)
    assert app.draw(datetime(2026, 1, 1, 12, 3, 9), True) is first  # the same picture, not even drawn again
    services.planes[0]["alt_baro"] += 1000
    app._update(42.217, -83.355, 50)
    assert app.draw(datetime(2026, 1, 1, 12, 3, 10), True).tobytes() != first.tobytes()


def test_the_map_is_drawn_once(app, monkeypatch):
    drawn, real = [], screens._map
    monkeypatch.setattr(screens, "_map", lambda *a: drawn.append(1) or real(*a))
    screens._blank.cache_clear()
    here = place(42.217, -83.355)
    for name in "ABCDEF":
        screens.clear(here, name)
    assert len(drawn) == 1


def test_letters_the_font_lacks_still_print():
    p = ink.Pen()
    assert p.text(10, 100, "Ștefan Łódź 東京 🛩", 20) > 50
    assert ink.fit("A" * 99, 50, 20).endswith("…") and ink.width(ink.fit("A" * 99, 50, 20), 20) <= 50
