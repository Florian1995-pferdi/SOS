"""Protokoll 2: Nachrichten, Rahmen und verbindliche Konstanten.

Transport bleibt UTF-8, eine JSON-Nachricht pro Zeile, höchstens 64 KiB.
Im Praxisnetz liegt darunter TLS; der Client prüft die hinterlegte Server-Identität.
"""
from __future__ import annotations

import json
import socket
from typing import Any

from praxisnotruf import PROTOCOL

MAX_FRAME = 65536
TCP_PORT = 5000
HTTP_PORT = 8080

# Ausgangswerte laut Redesign. In der Abnahme im Praxisnetz messen.
HEARTBEAT_INTERVAL = 2.0
STALE_AFTER = 6.0
MISSING_AFTER = 10.0
CLIENT_OFFLINE_AFTER = 8.0
HELLO_TIMEOUT = 5.0
WATCH_INTERVAL = 0.5
PAIRING_TTL = 600
MAX_ALARMS = 30
MAX_HISTORY = 100
MAX_EVENTS = 200
MAX_PROCESSED = 500
QUEUE_LIMIT = 64

PRESENCE = ("PRESENT", "STALE", "MISSING", "UNPAIRED", "OPTIONAL_OFF")
SYSTEM_STATES = ("BEREIT", "GESTÖRT", "ALARM")
ROLES = ("arbeitsplatz", "empfang")

# Client → Server
CLIENT_TYPES = frozenset({
    "hello",
    "heartbeat",
    "alarm",
    "confirm",
    "ack",
    "delivered",
})

# Server → Client
SERVER_TYPES = frozenset({
    "welcome",
    "error",
    "state",
    "heartbeat_ack",
    "result",
})


def encode_frame(message: dict[str, Any]) -> bytes:
    data = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(data) > MAX_FRAME:
        raise ValueError("Frame zu groß")
    return data


def decode_frame(line: bytes) -> dict[str, Any]:
    if len(line) > MAX_FRAME:
        raise ValueError("Frame zu groß")
    msg = json.loads(line.decode("utf-8"))
    if not isinstance(msg, dict):
        raise ValueError("Objekt erwartet")
    return msg


class Wire:
    """Zeilenrahmen. Teilrahmen überleben Socket-Timeouts."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buf = bytearray()

    def send(self, message: dict[str, Any]) -> None:
        self.sock.sendall(encode_frame(message))

    def recv(self) -> dict[str, Any] | None:
        while b"\n" not in self.buf:
            try:
                chunk = self.sock.recv(16384)
            except socket.timeout:
                return None
            if not chunk:
                raise EOFError("Verbindung beendet")
            self.buf.extend(chunk)
            if len(self.buf) > MAX_FRAME and b"\n" not in self.buf:
                raise ValueError("Frame zu groß")
        line, _, rest = self.buf.partition(b"\n")
        self.buf = bytearray(rest)
        return decode_frame(bytes(line))


def hello_message(
    *,
    room: str,
    pairing_code: str | None = None,
    client_id: str | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    msg: dict[str, Any] = {"type": "hello", "protocol": PROTOCOL, "room": room}
    if pairing_code is not None:
        msg["pairing_code"] = pairing_code
    if client_id is not None:
        msg["client_id"] = client_id
    if token is not None:
        msg["token"] = token
    return msg
