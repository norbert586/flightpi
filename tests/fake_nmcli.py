#!/usr/bin/env python3
"""A pretend NetworkManager for tests. State is a JSON file named by FAKE_WIFI.

  air:      {"HomeWiFi": {"password": "secret123", "signal": 78, "security": "WPA2"}}
  profiles: {uuid: {name, ssid, psk, mode, used}}
  active:   uuid or null
"""

import fcntl
import json
import os
import sys
import uuid as uuids

path = os.environ["FAKE_WIFI"]
args = sys.argv[1:]
with open(path + ".calls", "a") as f:
    f.write(json.dumps(args) + "\n")


def esc(text):
    return text.replace("\\", "\\\\").replace(":", "\\:")


def fail(text, code=4):
    print("Error: " + text, file=sys.stderr)
    sys.exit(code)


def option(name, default=None):
    if name in args:
        i = args.index(name)
        value = args[i + 1]
        del args[i:i + 2]
        return value
    return default


option("--wait")
lock = open(path + ".lock", "w")
fcntl.flock(lock, fcntl.LOCK_EX)
with open(path) as f:
    s = json.load(f)


def save():
    with open(path + ".new", "w") as f:
        json.dump(s, f)
    os.replace(path + ".new", path)


def works(p):
    if p["mode"] == "ap":
        return True
    net = s["air"].get(p["ssid"])
    return bool(net) and (not net["security"] or net["password"] == p["psk"])


def find(how, key):
    for u, p in s["profiles"].items():
        if (how == "uuid" and u == key) or (how == "id" and p["name"] == key):
            return u
    fail(f"unknown connection '{key}'.", 10)


active = s["profiles"].get(s["active"]) if s["active"] else None
if active and not works(active):  # the router went away
    s["active"], active = None, None
    save()
if not active and s.get("autoconnect", True) and not s.get("hold"):
    for u, p in s["profiles"].items():
        if p["mode"] != "ap" and works(p):
            s["active"], active = u, p
            save()
            break

fields = option("-g") or option("-f") or ""
if "-t" in args:
    args.remove("-t")

if args[:2] == ["device", "show"]:
    if fields.startswith("GENERAL"):
        print("100 (connected)" if active else "30 (disconnected)")
        print(esc(active["name"]) if active else "")
        print(s["active"] or "")
    else:
        print("192.168.1.42/24" if active and active["mode"] != "ap" else "")
elif args[:3] == ["device", "wifi", "list"]:
    if active and active["mode"] == "ap":
        fail("scanning while the hotspot is on doesn't work on a Pi", 1)
    for name, net in s["air"].items():
        mine = active and active["ssid"] == name
        row = {"SSID": esc(name), "SIGNAL": str(net["signal"]), "SECURITY": net["security"], "IN-USE": "*" if mine else " "}
        print(":".join(row[x] for x in fields.split(",")))
elif args[:2] == ["connection", "show"]:
    if len(args) == 2:
        for u, p in s["profiles"].items():
            row = {"UUID": u, "TYPE": "802-11-wireless", "TIMESTAMP": str(p["used"]), "NAME": esc(p["name"])}
            print(":".join(row[x] for x in fields.split(",")))
        print(":".join({"UUID": "x", "TYPE": "loopback", "TIMESTAMP": "0", "NAME": "lo"}[x] for x in fields.split(",")))
    else:
        print(esc(s["profiles"][find(args[2], args[3])]["ssid"]))
elif args[:2] == ["connection", "add"]:
    pairs = dict(zip(args[2::2], args[3::2], strict=True))
    u = str(uuids.uuid4())
    s["profiles"][u] = {"name": pairs["con-name"], "ssid": pairs["ssid"], "psk": pairs.get("wifi-sec.psk", ""),
                        "mode": pairs.get("802-11-wireless.mode", "infrastructure"), "used": 0}
    save()
    print(f"Connection '{pairs['con-name']}' ({u}) successfully added.")
elif args[:2] == ["connection", "up"]:
    u = find(args[2], args[3])
    p = s["profiles"][u]
    s["active"] = None
    if not works(p):
        save()
        fail("Connection activation failed: Secrets were required, but not provided." if p["ssid"] in s["air"]
             else "Connection activation failed: The Wi-Fi network could not be found")
    s["clock"] = s.get("clock", 0) + 1
    p["used"], s["active"] = s["clock"], u
    save()
elif args[:2] == ["connection", "down"]:
    u = find(args[2], args[3])
    if s["active"] == u:
        s["active"] = None
    save()
elif args[:2] == ["connection", "delete"]:
    u = find(args[2], args[3])
    del s["profiles"][u]
    if s["active"] == u:
        s["active"] = None
    save()
else:
    fail("fake nmcli doesn't know: " + " ".join(args), 2)
