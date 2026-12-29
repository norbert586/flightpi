#!/usr/bin/python3
"""Runs before every start. Undoes an update that failed to start three times.

Lives outside the version folders and uses nothing but Python itself, so a broken
update can't break it.
"""

import json
import os
import sys
from pathlib import Path

root = Path(sys.argv[1])
state = Path(sys.argv[2])
pending = state / "update-pending.json"


def point(link, folder):
    temp = root / (link + ".new")
    temp.unlink(missing_ok=True)
    temp.symlink_to(folder)
    os.replace(temp, root / link)


def main():
    if not pending.exists():
        return
    try:
        info = json.loads(pending.read_text())
        starts = int(info["starts"]) + 1
    except (ValueError, KeyError, TypeError):
        info, starts = {}, 99
    previous = root / "previous"
    if starts > 3 and previous.exists():
        bad, good = (root / "current").resolve(), previous.resolve()
        point("current", good)
        point("previous", bad)
        (state / "rolled-back.json").write_text(json.dumps({"from": bad.name}))
        pending.unlink()
        print(f"update {bad.name[:7]} kept failing, back to {good.name[:7]}")
        return
    info["starts"] = starts
    temp = pending.with_suffix(".tmp")
    temp.write_text(json.dumps(info))
    os.replace(temp, pending)


try:
    main()
except OSError as error:  # never stop the app from starting
    print("preflight:", error)
