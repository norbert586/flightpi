"""Temperature, memory, card space and uptime. Anything unreadable becomes None."""

import shutil
import subprocess


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def clock_is_set():
    """The Pi has no clock battery, so the time is wrong until it syncs online."""
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=5)
        return out.returncode != 0 or out.stdout.strip() != "no"
    except (OSError, subprocess.SubprocessError):
        return True


def power_problem():
    """True if the Pi has seen low voltage since it started (weak cable or plug)."""
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=5)
        return bool(int(out.stdout.strip().split("=")[1], 16) & 0x10001)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def snapshot(folder="/"):
    temp = _read("/sys/class/thermal/thermal_zone0/temp")
    memory = {}
    for line in (_read("/proc/meminfo") or "").splitlines():
        name, _, rest = line.partition(":")
        memory[name] = int(rest.split()[0]) // 1024 if rest.split() else 0
    uptime = _read("/proc/uptime")
    disk = shutil.disk_usage(folder)
    total = memory.get("MemTotal")
    return {
        "tempC": round(int(temp) / 1000) if temp else None,
        "memoryTotalMb": total,
        "memoryUsedMb": total - memory.get("MemAvailable", 0) if total else None,
        "cardUsedGb": round((disk.total - disk.free) / 1e9, 1),
        "cardTotalGb": round(disk.total / 1e9, 1),
        "uptimeHours": int(float(uptime.split()[0]) // 3600) if uptime else 0,
    }
