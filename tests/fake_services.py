"""Pretend flight data, route and photo services. `mode` picks how the main one behaves."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLANE = {"hex": "a4b1c2", "flight": "DAL1234 ", "r": "N301DN", "t": "A321", "alt_baro": 31025,
         "gs": 452.1, "lat": 42.30, "lon": -83.40, "seen_pos": 1.2,
         "track": 262.4, "baro_rate": 64, "category": "A3"}


class Services:
    def __init__(self, port=0):
        self.mode, self.backup_mode = "ok", "ok"
        self.planes = [dict(PLANE)]
        self.calls = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def send(self, code, data, kind="application/json", headers=()):
                body = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                outer.calls.append(self.path)
                try:
                    outer.answer(self)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()

    def answer(self, h):
        path = h.path
        if path.startswith("/fi/") or path.startswith("/lol/"):
            mode = self.mode if path.startswith("/fi/") else self.backup_mode
            if mode == "ok":
                h.send(200, {"ac": self.planes, "msg": "No error"})
            elif mode == "limit":
                h.send(429, {}, headers=[("Retry-After", "2")])
            elif mode == "broken":
                h.send(500, {})
            elif mode == "garbage":
                h.send(200, b"<html>oops</html>", "text/html")
            elif mode == "odd":
                h.send(200, {"ac": [None, 5, {}, {"lat": "x", "lon": None}, {"lat": 1, "lon": 2, "gs": "fast"}]})
            elif mode == "hang":
                time.sleep(30)
        elif "/aircraft/" in path:
            h.send(200, {"response": {"aircraft": {"type": "A321 211", "manufacturer": "Airbus",
                                                   "registered_owner": "Delta Air Lines"}}})
        elif "/callsign/" in path:
            if path.endswith("NOROUTE"):
                return h.send(404, {"response": "unknown callsign"})
            h.send(200, {"response": {"flightroute": {
                "airline": {"name": "Delta Air Lines"},
                "origin": {"iata_code": "DTW", "municipality": "Detroit", "latitude": 42.21, "longitude": -83.35},
                "destination": {"iata_code": "LAX", "municipality": "Los Angeles", "latitude": 33.94, "longitude": -118.41}}}})
        else:
            h.send(404, {})
