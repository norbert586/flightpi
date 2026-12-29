"""The PIN shown on the little screen, and the pass a phone gets for typing it."""

import hmac
import secrets
import threading
import time


class Pin:
    SHOW_FOR = 120       # seconds the PIN stays on the screen
    PASS_LASTS = 1800    # seconds a phone stays unlocked after its last change
    MAX_WRONG = 5
    LOCK_FOR = 60

    def __init__(self, now=time.monotonic):
        self._now = now
        self._lock = threading.Lock()
        self._pin = None
        self._until = 0
        self._wrong = 0
        self._locked_until = 0
        self._passes = {}

    def show(self):
        with self._lock:
            if self._pin is None or self._now() >= self._until:
                self._pin = f"{secrets.randbelow(10000):04d}"
            self._until = self._now() + self.SHOW_FOR

    def visible(self):
        """The PIN to draw, or None when nobody is asking for it."""
        with self._lock:
            return self._pin if self._pin and self._now() < self._until else None

    def check(self, typed):
        """Return a pass for the right PIN. Raises PermissionError otherwise."""
        with self._lock:
            now = self._now()
            if now < self._locked_until:
                raise PermissionError("Too many tries. Wait a minute.")
            if self._pin is None or now >= self._until:
                raise PermissionError("That PIN has expired. Close this and try again.")
            if not hmac.compare_digest(self._pin.encode(), str(typed).encode()):
                self._wrong += 1
                if self._wrong >= self.MAX_WRONG:
                    self._wrong, self._pin = 0, None
                    self._locked_until = now + self.LOCK_FOR
                raise PermissionError("That PIN doesn't match.")
            self._wrong, self._pin = 0, None  # each PIN works once
            token = secrets.token_urlsafe(24)
            self._passes[token] = now + self.PASS_LASTS
            return token

    def allows(self, token):
        with self._lock:
            now = self._now()
            self._passes = {t: end for t, end in self._passes.items() if end > now}
            if not token or token not in self._passes:
                return False
            self._passes[token] = now + self.PASS_LASTS
            return True
