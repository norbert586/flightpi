"""One row per plane shown, in SQLite."""

import logging
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

log = logging.getLogger("history")


class History:
    SAME_VISIT = timedelta(minutes=20)

    def __init__(self, path):
        self._lock = threading.Lock()
        self._path = path
        self._last = {}
        try:
            self._open()
        except sqlite3.DatabaseError:
            log.error("history file was damaged, starting a new one")
            path.replace(path.with_name(path.name + ".damaged"))
            self._open()

    def _open(self):
        self._db = sqlite3.connect(self._path, check_same_thread=False)
        # WAL with FULL sync: a power cut can lose the last row, not the file.
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute("""CREATE TABLE IF NOT EXISTS sightings (
            id INTEGER PRIMARY KEY, seen_at TEXT NOT NULL, hex TEXT, callsign TEXT, reg TEXT, type TEXT,
            model TEXT, airline TEXT, origin TEXT, destination TEXT, altitude_ft REAL, miles REAL)""")
        self._db.execute("CREATE INDEX IF NOT EXISTS by_plane ON sightings (hex)")
        self._db.commit()

    def add(self, plane, info, now=None):
        now = now or datetime.now(timezone.utc)
        key = (plane["hex"], plane["callsign"])
        with self._lock:
            before = self._last.get(key)
            self._last = {k: t for k, t in self._last.items() if now - t < self.SAME_VISIT}
            self._last[key] = now
            if before and now - before < self.SAME_VISIT:
                return False
            row = (now.isoformat(timespec="seconds"), plane["hex"], plane["callsign"], plane["reg"],
                   plane["type"], info["model"], info["airline"] or info["owner"],
                   info["from"] and info["from"]["code"], info["to"] and info["to"]["code"],
                   plane["altitude_ft"], round(plane["miles"], 1))
            with self._db:
                self._db.execute("""INSERT INTO sightings (seen_at, hex, callsign, reg, type, model, airline,
                    origin, destination, altitude_ft, miles) VALUES (?,?,?,?,?,?,?,?,?,?,?)""", row)
            return True

    def visits(self, code):
        with self._lock:
            return self._db.execute("SELECT count(*) FROM sightings WHERE hex = ?", (code,)).fetchone()[0]

    def last(self):
        with self._lock:
            row = self._db.execute("""SELECT seen_at, callsign, reg, hex, origin, destination
                FROM sightings ORDER BY id DESC LIMIT 1""").fetchone()
        if not row:
            return None
        return {"at": datetime.fromisoformat(row[0]), "name": row[1] or row[2] or row[3],
                "from": row[4], "to": row[5]}

    def close(self):
        with self._lock:
            self._db.close()
