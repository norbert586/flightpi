import shutil
import subprocess

import pytest

from pibase.wifi import HOTSPOT, Wifi, WifiError, security_args, split_terse


@pytest.fixture
def wifi(radio, clock):
    return Wifi(now=clock)


def run_for(wifi, clock, seconds):
    for _ in range(int(seconds / 5)):
        clock.t += 5
        wifi.tick()


def test_splits_names_with_colons():
    assert split_terse(r"a\:b:c\\:") == ["a:b", "c\\", ""]


def test_connects_and_reports(wifi, radio):
    radio.save_network("HomeWiFi", "secret123")
    wifi.tick()
    assert (wifi.state, wifi.network, wifi.signal, wifi.address) == ("online", "HomeWiFi", 78, "192.168.1.42")


def test_hotspot_only_after_a_minute(wifi, radio, clock):
    run_for(wifi, clock, 50)
    assert wifi.state == "starting"
    run_for(wifi, clock, 15)
    assert wifi.state == "setup" and radio.on() == "FlightPi-Setup"
    assert [n["name"] for n in wifi.scan()] == ["HomeWiFi", "Odd: Name\\", "Cafe"]  # kept from before


def test_join_from_hotspot(wifi, radio, clock):
    run_for(wifi, clock, 70)
    wifi.join("HomeWiFi", "secret123")
    assert wifi.state == "online" and radio.on() == "HomeWiFi" and wifi.problem == ""


def test_wrong_password_brings_hotspot_back(wifi, radio, clock):
    run_for(wifi, clock, 70)
    wifi.join("HomeWiFi", "wrongwrong")
    assert wifi.state == "setup" and "Check the password" in wifi.problem
    assert radio.names() == [HOTSPOT]  # the bad attempt isn't kept


def test_failed_switch_goes_back_to_the_old_network(wifi, radio):
    radio.save_network("HomeWiFi", "secret123")
    wifi.tick()
    radio.put(autoconnect=False)  # so only our own code can bring it back
    wifi.join("Odd: Name\\", "wrongwrong")
    assert wifi.state == "online" and radio.on() == "HomeWiFi" and wifi.problem


def test_odd_name_and_open_network(wifi, radio):
    radio.save_network("HomeWiFi", "secret123")
    wifi.tick()
    wifi.scan()
    wifi.join("Odd: Name\\", "secret456")
    assert wifi.network == "Odd: Name\\" == radio.on()
    wifi.join("Cafe", "")
    assert wifi.network == "Cafe"


def test_new_router_password_replaces_old(wifi, radio):
    radio.save_network("HomeWiFi", "oldpassword")
    wifi.scan()
    wifi.join("HomeWiFi", "secret123")
    assert wifi.state == "online" and radio.names().count("HomeWiFi") == 1


def test_comes_back_after_router_reboot(wifi, radio, clock):
    radio.save_network("HomeWiFi", "secret123")
    wifi.tick()
    air = radio.get()["air"]
    radio.put(air={})
    run_for(wifi, clock, 80)
    assert wifi.state == "setup"
    radio.put(air=air)
    run_for(wifi, clock, 310)
    assert wifi.state == "online" and radio.on() == "HomeWiFi"


def test_hotspot_stays_while_someone_is_using_it(wifi, radio, clock):
    radio.save_network("Gone", "whatever1")
    run_for(wifi, clock, 70)
    radio.save_network("HomeWiFi", "secret123", "22222222-2222-2222-2222-222222222222")
    for _ in range(100):
        wifi.last_used = clock.t
        run_for(wifi, clock, 5)
    assert wifi.state == "setup"
    run_for(wifi, clock, 130)
    assert wifi.state == "online"


def test_forget(wifi, radio):
    radio.save_network("HomeWiFi", "secret123")
    radio.save_network("Cafe", "", "22222222-2222-2222-2222-222222222222")
    wifi.tick()
    with pytest.raises(WifiError):
        wifi.forget("HomeWiFi")
    wifi.forget("Cafe")
    assert radio.names() == ["HomeWiFi"]


def test_no_networkmanager(clock, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    wifi = Wifi(now=clock)
    wifi.tick()
    assert wifi.state == "starting"
    clock.t += 61
    wifi.tick()
    assert wifi.state == "offline"  # so the screen stops saying it's still looking


@pytest.mark.parametrize("kind,method", [("WPA2", "wpa-psk"), ("WPA1 WPA2", "wpa-psk"),
                                         ("WPA2 WPA3", "wpa-psk"), ("WPA3", "sae")])
def test_security(kind, method):
    assert security_args(kind, "password1")[1] == method


@pytest.mark.parametrize("kind", ["WEP", "WPA2 802.1X"])
def test_unsupported_security(kind):
    with pytest.raises(WifiError):
        security_args(kind, "password1")


@pytest.mark.skipif(not shutil.which("nmcli"), reason="needs the real nmcli")
def test_real_nmcli_accepts_our_commands(monkeypatch):
    """--offline makes the real nmcli check every setting without a WiFi device."""
    wifi, sent = Wifi(), []
    monkeypatch.setattr(wifi, "_nm", lambda *a, **k: sent.append(a))
    wifi._start_hotspot()
    adds = [a for a in sent if a[:2] == ("connection", "add")]
    adds.append(("connection", "add", "type", "wifi", "ifname", "wlan0", "con-name", "-odd", "ssid", "-odd",
                 *security_args("WPA2", "password1")))
    adds.append(("connection", "add", "type", "wifi", "ifname", "wlan0", "con-name", "x", "ssid", "x",
                 *security_args("WPA3", "password1")))
    assert len(adds) == 3
    for command in adds:
        done = subprocess.run(["nmcli", "--offline", *command], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
