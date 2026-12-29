"""The web page's server. Serves web/ and a small JSON API."""

import ipaddress
import logging
import time
from pathlib import Path

from flask import Flask, Response, jsonify, redirect, request

from . import __version__, health
from .updates import UpdateError
from .wifi import HOTSPOT_ADDRESS, WifiError

log = logging.getLogger("web")
WEB = Path(__file__).resolve().parent.parent / "web"
FILES = {"app.js": "text/javascript", "pi-api.js": "text/javascript", "style.css": "text/css"}


def _known_host(host):
    """Only answer to our own names, so other websites can't reach in via DNS tricks."""
    name = host.rsplit(":", 1)[0].strip("[]").lower() if host else ""
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name == "localhost" or name.endswith(".local") or (name and "." not in name)


def make_app(core):
    web = Flask(__name__, static_folder=None)
    web.config["MAX_CONTENT_LENGTH"] = 16 * 1024

    def problem(text, status=400, code=None):
        return jsonify(error=text, code=code), status

    @web.before_request
    def guard():
        core.wifi.last_used = time.monotonic()
        if not _known_host(request.host):
            # A phone that just joined the hotspot asks for some website to see if it
            # has internet. Sending it here makes the page pop up by itself.
            if core.wifi.state == "setup" and request.method == "GET":
                return redirect(f"http://{HOTSPOT_ADDRESS}/#wifi", 302)
            return problem("Unknown address.", 403)
        open_to_all = request.method == "GET" and request.path != "/api/report"
        if not open_to_all and request.path not in ("/api/pin/show", "/api/pin/check"):
            if not core.pin.allows(request.headers.get("X-FlightPi-Pass")):
                return problem("It locked itself. Enter the PIN again.", 401, "pin")

    @web.errorhandler(WifiError)
    @web.errorhandler(UpdateError)
    @web.errorhandler(ValueError)
    def expected(error):
        return problem(str(error))

    @web.errorhandler(404)
    def missing(_):
        if core.wifi.state == "setup" and not request.path.startswith("/api/"):
            return redirect("/#wifi", 302)
        return problem("Not found.", 404)

    @web.errorhandler(500)
    def broken(_):
        return problem("Something went wrong on the FlightPi. The debug report has the details.", 500)

    def body(*names):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("Bad request.")
        values = [data.get(name, "") for name in names]
        if not all(isinstance(v, str) for v in values):
            raise ValueError("Bad request.")
        return values if len(names) != 1 else values[0]

    # ---------- page ----------

    @web.get("/")
    def index():
        html = (WEB / "index.html").read_text().replace("demo-api.js", "pi-api.js")
        return Response(html, mimetype="text/html", headers={"Cache-Control": "no-cache"})

    @web.get("/<name>")
    def file(name):
        if name not in FILES:
            return missing(None)
        return Response((WEB / name).read_text(), mimetype=FILES[name], headers={"Cache-Control": "no-cache"})

    # ---------- reading ----------

    @web.get("/api/status")
    def status():
        w = core.wifi
        connected = w.state == "online"
        return jsonify(
            mode="setup" if w.state in ("setup", "joining") else "normal",
            wifi={"name": w.network, "signal": w.signal or 0} if connected else None,
            notice=w.problem or core.notice,
            version=f"{__version__} ({core.updates.version()})",
            flights=core.app.status(connected),
            **health.snapshot(core.state_dir))

    @web.get("/api/wifi")
    def wifi():
        networks = core.wifi.scan(fresh=request.args.get("fresh") == "1")
        names = list(dict.fromkeys(name for name, _ in core.wifi.saved()))
        return jsonify(connected=core.wifi.network, saved=names,
                       networks=[{k: n[k] for k in ("name", "signal", "locked")} for n in networks])

    @web.get("/api/settings")
    def settings():
        return jsonify({k: core.settings[k] for k in ("brightness", "lat", "lon")})

    # ---------- PIN ----------

    @web.post("/api/pin/show")
    def show_pin():
        core.pin.show()
        return jsonify(ok=True)

    @web.post("/api/pin/check")
    def check_pin():
        try:
            return jsonify(token=core.pin.check(body("pin")))
        except PermissionError as error:
            return problem(str(error), 403, "pin")

    # ---------- changing things (needs the PIN) ----------

    @web.post("/api/wifi/join")
    def join():
        name, password = body("name", "password")
        if not 1 <= len(name.encode()) <= 32:
            raise ValueError("Pick a network.")
        network = next((n for n in core.wifi.scan() if n["name"] == name), None)
        saved = name in {ssid for ssid, _ in core.wifi.saved()}
        if network and network["locked"] and not saved and not 8 <= len(password) <= 63:
            raise ValueError("WiFi passwords are 8 to 63 characters.")
        # Answer first: switching networks cuts the phone off from us.
        core.wifi.join_later(name, password)
        return jsonify(pending=True)

    @web.post("/api/wifi/forget")
    def forget():
        core.wifi.forget(body("name"))
        return jsonify(ok=True)

    @web.post("/api/settings")
    def save():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not set(data) <= {"brightness", "lat", "lon"}:
            raise ValueError("Bad request.")
        core.settings.update(data)
        return jsonify(ok=True)

    @web.get("/api/report")
    def debug_report():
        return Response(core.report(), mimetype="text/plain")

    @web.post("/api/action")
    def action():
        name = body("action")
        if name == "restart":
            core.restart_soon()
            return jsonify(message="Restarting. Give it a minute.")
        if name == "update":
            if not core.updates.update():
                return jsonify(message="Already on the latest version.")
            core.restart_soon()
            return jsonify(message="Updated. Restarting now.")
        if name == "rollback":
            core.updates.roll_back()
            core.restart_soon()
            return jsonify(message="Going back to the last version. Restarting now.")
        raise ValueError("Unknown action.")

    return web


def serve(core, port):
    from waitress import create_server
    return create_server(make_app(core), host="0.0.0.0", port=port, threads=4, ident=None)
