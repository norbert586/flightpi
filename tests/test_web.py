import types

import pytest

from pibase import web
from pibase.pin import Pin
from pibase.settings import Settings
from pibase.wifi import Wifi


@pytest.fixture
def pi(radio, tmp_path):
    radio.save_network("HomeWiFi", "secret123")
    wifi = Wifi()
    wifi.tick()
    joined, restarts = [], []
    wifi.join_later = lambda *a: joined.append(a)
    core = types.SimpleNamespace(
        wifi=wifi, pin=Pin(), settings=Settings(tmp_path / "s.json"), notice="", state_dir=tmp_path,
        updates=types.SimpleNamespace(version=lambda: "abc1234", update=lambda: False),
        app=types.SimpleNamespace(status=lambda online: {"ok": True, "error": None, "lastPlane": None, "secondsAgo": None}),
        report=lambda: "report", restart_soon=lambda: restarts.append(1))
    client = web.make_app(core).test_client()
    return types.SimpleNamespace(core=core, client=client, joined=joined, restarts=restarts)


def unlock(pi):
    pi.client.post("/api/pin/show", json={})
    token = pi.client.post("/api/pin/check", json={"pin": pi.core.pin.visible()}).get_json()["token"]
    return {"X-FlightPi-Pass": token}


CHANGES = [("post", "/api/wifi/join"), ("post", "/api/wifi/forget"), ("post", "/api/settings"),
           ("post", "/api/action"), ("get", "/api/report")]


@pytest.mark.parametrize("method,path", CHANGES)
def test_everything_that_matters_needs_the_pin(pi, method, path):
    for headers in ({}, {"X-FlightPi-Pass": "guess"}):
        assert getattr(pi.client, method)(path, json={}, headers=headers).status_code == 401
    assert not pi.joined and not pi.restarts


def test_page_loads_the_real_api(pi):
    page = pi.client.get("/").text
    assert "pi-api.js" in page and "demo-api.js" not in page
    for name in ("app.js", "pi-api.js", "style.css"):
        assert pi.client.get("/" + name).status_code == 200


@pytest.mark.parametrize("path", ["/../install.sh", "/..%2finstall.sh", "/demo-api.js", "/settings.json"])
def test_no_other_files(pi, path):
    assert pi.client.get(path).status_code == 404


def test_reading(pi):
    s = pi.client.get("/api/status").get_json()
    assert s["mode"] == "normal" and s["wifi"] == {"name": "HomeWiFi", "signal": 78} and s["cardTotalGb"] > 0
    w = pi.client.get("/api/wifi").get_json()
    assert w["connected"] == "HomeWiFi" and w["saved"] == ["HomeWiFi"] and len(w["networks"]) == 3
    assert "security" not in w["networks"][0]


def test_changes_with_the_pin(pi):
    h = unlock(pi)
    assert pi.client.post("/api/settings", json={"brightness": 40, "lat": 1, "lon": 2}, headers=h).status_code == 200
    assert pi.core.settings["brightness"] == 40
    assert pi.client.post("/api/wifi/join", json={"name": "Cafe", "password": ""}, headers=h).get_json() == {"pending": True}
    assert pi.joined == [("Cafe", "")]
    assert pi.client.get("/api/report", headers=h).text == "report"
    assert "latest" in pi.client.post("/api/action", json={"action": "update"}, headers=h).get_json()["message"]
    assert pi.client.post("/api/action", json={"action": "restart"}, headers=h).status_code == 200 and pi.restarts == [1]


@pytest.mark.parametrize("path,data", [
    ("/api/settings", {"brightness": 500}), ("/api/settings", {"radius_nm": 9}), ("/api/settings", [1]),
    ("/api/wifi/join", {"name": "", "password": ""}), ("/api/wifi/join", {"name": 5}),
    ("/api/wifi/join", {"name": "Odd: Name\\", "password": "short"}),
    ("/api/wifi/forget", {"name": "HomeWiFi"}), ("/api/action", {"action": "format"})])
def test_bad_requests_get_a_clear_no(pi, path, data):
    r = pi.client.post(path, json=data, headers=unlock(pi))
    assert r.status_code == 400 and r.get_json()["error"]
    assert not pi.joined


def test_other_websites_cannot_use_it(pi):
    assert pi.client.get("/api/settings", headers={"Host": "evil.example.com"}).status_code == 403
    for host in ("192.168.1.42", "flightpi.local", "flightpi", "localhost:80", "[::1]"):
        assert pi.client.get("/api/status", headers={"Host": host}).status_code == 200


def test_phone_popup_during_setup(pi):
    pi.core.wifi.state = "setup"
    r = pi.client.get("/hotspot-detect.html", headers={"Host": "captive.apple.com"})
    assert r.status_code == 302 and r.headers["Location"] == "http://10.42.0.1/#wifi"
    assert pi.client.get("/api/status").get_json()["mode"] == "setup"
