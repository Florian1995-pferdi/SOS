"""Hält eine gekoppelte Sitzung mit Heartbeats, bis der Prozess hart beendet wird."""
from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from praxisnotruf.protocol import Wire


def main() -> int:
    host, port, client_id, token, room, ready_path = sys.argv[1:7]
    sock = socket.create_connection((host, int(port)), timeout=3)
    sock.settimeout(0.2)
    wire = Wire(sock)
    wire.send({
        "type": "hello",
        "protocol": 2,
        "room": room,
        "client_id": client_id,
        "token": token,
    })
    welcomed = False
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        msg = wire.recv()
        if msg and msg.get("type") == "welcome":
            welcomed = True
            break
        if msg and msg.get("type") == "error":
            raise SystemExit(msg.get("message"))
    if not welcomed:
        raise SystemExit("keine Anmeldung")
    Path(ready_path).write_text("ready", encoding="utf-8")
    while True:
        wire.send({
            "type": "heartbeat",
            "client_time": time.time(),
            "ui_ready": True,
            "audio_ready": True,
        })
        end = time.monotonic() + 0.2
        while time.monotonic() < end:
            wire.recv()
        time.sleep(0.05)


if __name__ == "__main__":
    raise SystemExit(main())
