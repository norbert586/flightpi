"""Update from GitHub, and go back if the new version doesn't work.

Each version lives in its own folder; `current` and `previous` are links.
An update is downloaded next to the running one, checked, then switched to. The new
version has to run well for two minutes to be kept. deploy/preflight.py runs before
every start and switches back if it fails to do that three times.
"""

import json
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import io
from pathlib import Path

from .settings import write_atomic

log = logging.getLogger("updates")


class UpdateError(Exception):
    """Has a message that's fine to show on the page."""


class Updates:
    def __init__(self, root, state_dir, branch):
        self.root = Path(root)
        self.pending = Path(state_dir) / "update-pending.json"
        self.rolled_back = Path(state_dir) / "rolled-back.json"
        self.branch = branch
        current = self._target("current")
        # Read once: after an update this still names the version that's running until we restart.
        self._running = current.name[:7] if current else "dev"

    def _git(self, *args, timeout=120):
        try:
            done = subprocess.run(["git", "-C", str(self.root / "repo"), *args],
                                  capture_output=True, timeout=timeout,
                                  env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        except (OSError, subprocess.SubprocessError):
            raise UpdateError("Couldn't reach GitHub.") from None
        if done.returncode:
            log.warning("git %s failed: %s", args[0], done.stderr.decode(errors="replace").strip()[-300:])
            raise UpdateError("Couldn't download the update from GitHub.")
        return done.stdout

    def _target(self, link):
        try:
            return (self.root / link).resolve(strict=True)
        except OSError:
            return None

    def _point(self, link, folder):
        temp = self.root / (link + ".new")
        temp.unlink(missing_ok=True)
        temp.symlink_to(folder)
        os.replace(temp, self.root / link)

    def version(self):
        return self._running

    def install(self, commit):
        """Unpack one commit into its own folder and make sure it starts."""
        folder = self.root / "releases" / commit
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        try:
            with tarfile.open(fileobj=io.BytesIO(self._git("archive", commit))) as tar:
                tar.extractall(folder, filter="data")
            check = subprocess.run([sys.executable, "-m", "pibase", "--check"], cwd=folder,
                                   capture_output=True, text=True, timeout=120)
            if check.returncode:
                log.error("new version failed its check: %s", check.stderr.strip()[-500:])
                raise UpdateError("The new version failed its check, so nothing changed.")
        except (UpdateError, subprocess.SubprocessError, tarfile.TarError, OSError) as error:
            shutil.rmtree(folder, ignore_errors=True)
            if isinstance(error, UpdateError):
                raise
            raise UpdateError("The new version couldn't be installed, so nothing changed.") from None
        os.sync()
        return folder

    def update(self):
        """True if there's a new version ready; the caller should then restart."""
        self._git("fetch", "--depth", "1", "origin", self.branch)
        commit = self._git("rev-parse", "FETCH_HEAD").decode().strip()
        current = self._target("current")
        if current and current.name == commit:
            return False
        folder = self.install(commit)
        write_atomic(self.pending, json.dumps({"commit": commit, "starts": 0}))
        if current:
            self._point("previous", current)
        self._point("current", folder)
        log.info("switched to %s", commit[:7])
        return True

    def roll_back(self):
        current, previous = self._target("current"), self._target("previous")
        if not previous or previous == current:
            raise UpdateError("There's no earlier version to go back to.")
        self.pending.unlink(missing_ok=True)
        self._point("current", previous)
        self._point("previous", current)
        log.info("went back to %s", previous.name[:7])

    def confirm(self):
        """Called once this version has been running well."""
        if self.pending.exists():
            self.pending.unlink()
            log.info("new version is working, keeping it")
        keep = {self._target("current"), self._target("previous")}
        for folder in (self.root / "releases").glob("*"):
            if folder.resolve() not in keep:
                shutil.rmtree(folder, ignore_errors=True)

    def take_notice(self):
        """A message if the last update was undone automatically. Shown once."""
        if not self.rolled_back.exists():
            return ""
        self.rolled_back.unlink(missing_ok=True)
        return "The last update didn't work, so FlightPi went back to the version before it."
