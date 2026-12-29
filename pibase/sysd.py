"""Tells systemd we're alive. If the pings stop, systemd restarts the app."""

import os
import socket


_ADDRESS = os.environ.pop("NOTIFY_SOCKET", None)  # popped so programs we run don't use it too


def notify(message):
    address = _ADDRESS
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(message.encode(), address)
    except OSError:
        pass
