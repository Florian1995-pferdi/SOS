"""Kleiner mDNS-Antworter für praxisnotruf.local."""
from __future__ import annotations

import socket
import struct
import threading


def _encode_name(name: str) -> bytes:
    parts = name.strip(".").split(".")
    out = bytearray()
    for part in parts:
        raw = part.encode("utf-8")
        out.append(len(raw))
        out.extend(raw)
    out.append(0)
    return bytes(out)


def _local_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("1.1.1.1", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


class MdnsAnnouncer(threading.Thread):
    def __init__(self, hostname: str = "praxisnotruf.local"):
        super().__init__(daemon=True, name="mdns")
        self.hostname = hostname
        self.stop = threading.Event()
        self.sock: socket.socket | None = None

    def run(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", 5353))
            membership = struct.pack("4s4s", socket.inet_aton("224.0.0.251"), socket.inet_aton("0.0.0.0"))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
            sock.settimeout(0.5)
            self.sock = sock
        except OSError:
            return
        while not self.stop.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if self.hostname.encode("utf-8") not in data and b"praxisnotruf" not in data:
                continue
            try:
                sock.sendto(self._answer(), addr)
            except OSError:
                continue

    def _answer(self) -> bytes:
        # Minimal DNS response: one A record for praxisnotruf.local.
        name = _encode_name(self.hostname)
        header = struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 0)
        record = name + struct.pack("!HHIH", 1, 1, 120, 4) + socket.inet_aton(_local_ip())
        return header + record

    def close(self) -> None:
        self.stop.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
