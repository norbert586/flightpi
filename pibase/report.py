"""The debug report: health plus recent logs, with private things taken out."""

import re
from collections import deque
from datetime import datetime
from pathlib import Path

from . import __version__, health


def clean(text, secrets):
    """Remove known secrets, then anything that looks like a location or address."""
    for secret in sorted({str(s) for s in secrets if s not in (None, "")}, key=len, reverse=True):
        if len(secret) >= 3:
            text = text.replace(secret, "[removed]")
    text = re.sub(r"(lat|lon)([/=: ]+)-?\d+(\.\d+)?", r"\1\2[removed]", text, flags=re.I)
    text = re.sub(r"-?\d{1,3}\.\d{3,}", "[removed]", text)
    text = re.sub(r"\b([0-9a-f]{2}:){5}[0-9a-f]{2}\b", "[removed]", text, flags=re.I)
    return re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "[removed]", text)


def build(version, wifi, app, log_file, secrets):
    s = health.snapshot()
    power = {True: "LOW VOLTAGE seen, try another cable or plug", False: "ok", None: "unknown"}
    lines = [
        "FlightPi debug report",
        f"Made: {datetime.now():%Y-%m-%d %H:%M}",
        f"Version: {__version__} ({version})",
        f"WiFi: {wifi.state}, signal {wifi.signal if wifi.signal is not None else '-'}%",
        f"WiFi problem: {'yes, see log' if wifi.problem else 'none'}",
        *(f"{name}: {value}" for name, value in app.items()),
        f"Temperature: {s['tempC']} C",
        f"Power: {power[health.power_problem()]}",
        f"Memory: {s['memoryUsedMb']} of {s['memoryTotalMb']} MB",
        f"Card: {s['cardUsedGb']} of {s['cardTotalGb']} GB",
        f"Up: {s['uptimeHours']} hours",
        "",
        "Recent log",
    ]
    tail = deque(maxlen=300)
    for path in (Path(str(log_file) + ".1"), Path(log_file)):
        if path.exists():
            with open(path, errors="replace") as f:
                tail.extend(line.rstrip("\n") for line in f)
    return clean("\n".join([*lines, *tail]), secrets)
