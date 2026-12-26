"""Protokoll-2-Netzwerkworker für den Windows-Client."""
from __future__ import annotations

import json
import queue
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from praxisnotruf.client_state import ClientMachine
from praxisnotruf.protocol import CLIENT_OFFLINE_AFTER, HEARTBEAT_INTERVAL, Wire
from praxisnotruf.store import load_json_if_exists, restrict_file, save_json
from praxisnotruf.tlsutil import cert_fingerprint, client_context


def default_settings() -> dict[str, Any]:
    return {
        "server_host": "",
        "server_port": 5000,
        "http_port": 8080,
        "room": "",
        "pairing_code": "",
        "client_id": "",
        "token": "",
        "role": "",
        "tls": True,
        "server_fingerprint": "",
        "hotkey": "F1+F10",
    }


def settings_ready(cfg: dict[str, Any]) -> bool:
    if not cfg.get("server_host") or not cfg.get("room"):
        return False
    if cfg.get("client_id") and cfg.get("token"):
        return True
    return bool(cfg.get("pairing_code"))


class ClientNetwork(threading.Thread):
    def __init__(self, cfg: dict[str, Any], events: queue.Queue, machine: ClientMachine, settings_path: Path | None = None):
        super().__init__(daemon=True)
        self.cfg = dict(cfg)
        self.events = events
        self.machine = machine
        self.settings_path = settings_path
        self.commands: queue.Queue[dict[str, Any]] = queue.Queue()
        self.stop = threading.Event()
        self.change = threading.Event()
        self.lock = threading.Lock()
        self.ui_ready = True
        self.audio_ready = True

    def configure(self, cfg: dict[str, Any]) -> None:
        with self.lock:
            self.cfg = dict(cfg)
        self.change.set()

    def request(self, kind: str, alarm_id: str | None = None, **extra: Any) -> str | None:
        req = str(uuid.uuid4())
        if not self.machine.begin_send(kind, req):
            self.events.put({"type": "machine"})
            return None
        payload = {"type": kind, "request_id": req, "alarm_id": alarm_id}
        payload.update(extra)
        self.commands.put(payload)
        self.events.put({"type": "machine"})
        return req

    def delivered(self, alarm_id: str) -> None:
        self.commands.put({"type": "delivered", "alarm_id": alarm_id})

    def fetch_roster(self) -> list[dict[str, Any]]:
        host = self.cfg.get("server_host")
        port = int(self.cfg.get("http_port") or 8080)
        if not host:
            return []
        with urlopen(f"http://{host}:{port}/roster", timeout=3) as response:
            body = json.loads(response.read().decode("utf-8"))
        return list(body.get("rooms") or [])

    def run(self) -> None:
        while not self.stop.is_set():
            with self.lock:
                cfg = dict(self.cfg)
            self.change.clear()
            if not settings_ready(cfg):
                self.machine.configure(False)
                self.events.put({"type": "machine"})
                self.change.wait(1)
                continue
            self.machine.configure(True, cfg.get("room") or "")
            self.machine.connecting()
            self.events.put({"type": "machine"})
            sock = None
            try:
                sock = socket.create_connection((cfg["server_host"], int(cfg.get("server_port") or 5000)), timeout=3)
                fingerprint = ""
                if cfg.get("tls", True):
                    sock = client_context().wrap_socket(sock, server_hostname=cfg["server_host"])
                    fingerprint = cert_fingerprint(sock.getpeercert(binary_form=True) or b"")
                    pinned = str(cfg.get("server_fingerprint") or "")
                    if pinned and pinned != fingerprint:
                        raise OSError("Server-Identität stimmt nicht")
                    if not pinned and cfg.get("client_id") and cfg.get("token"):
                        raise OSError("Server-Identität fehlt; neu koppeln")
                sock.settimeout(0.2)
                wire = Wire(sock)
                hello = {"type": "hello", "protocol": 2, "room": cfg["room"]}
                if cfg.get("client_id") and cfg.get("token"):
                    hello["client_id"] = cfg["client_id"]
                    hello["token"] = cfg["token"]
                else:
                    hello["pairing_code"] = cfg.get("pairing_code")
                wire.send(hello)
                last_rx = time.monotonic()
                last_hb = 0.0
                registered = False
                pending_since: dict[str, float] = {}
                while not self.stop.is_set() and not self.change.is_set():
                    now = time.monotonic()
                    if now - last_rx > CLIENT_OFFLINE_AFTER:
                        raise OSError("Server antwortet nicht")
                    if registered and now - last_hb >= HEARTBEAT_INTERVAL:
                        wire.send({
                            "type": "heartbeat",
                            "client_time": time.time(),
                            "ui_ready": self.ui_ready,
                            "audio_ready": self.audio_ready,
                        })
                        last_hb = now
                    while registered:
                        try:
                            cmd = self.commands.get_nowait()
                        except queue.Empty:
                            break
                        wire.send(cmd)
                        if cmd.get("request_id"):
                            pending_since[cmd["request_id"]] = now
                    for req, started in list(pending_since.items()):
                        if now - started > CLIENT_OFFLINE_AFTER:
                            self.machine.send_timeout()
                            pending_since.pop(req, None)
                            self.events.put({"type": "machine"})
                    msg = wire.recv()
                    if msg is None:
                        continue
                    last_rx = time.monotonic()
                    kind = msg.get("type")
                    if kind == "error":
                        raise OSError(str(msg.get("message") or "Anmeldung abgelehnt"))
                    if kind == "welcome":
                        registered = True
                        self.machine.welcome(msg)
                        if msg.get("token") and self.settings_path is not None:
                            cfg["client_id"] = msg["client_id"]
                            cfg["token"] = msg["token"]
                            cfg["room"] = msg["room"]
                            cfg["role"] = msg.get("role") or ""
                            cfg["pairing_code"] = ""
                            if fingerprint:
                                cfg["server_fingerprint"] = fingerprint
                            elif msg.get("server_fingerprint"):
                                cfg["server_fingerprint"] = msg.get("server_fingerprint")
                            save_json(self.settings_path, cfg)
                            restrict_file(self.settings_path)
                            with self.lock:
                                self.cfg = dict(cfg)
                        self.events.put({"type": "welcome", **msg})
                        self.events.put({"type": "machine"})
                    elif kind == "state" and registered:
                        self.machine.apply_state(msg)
                        self.events.put(msg)
                        self.events.put({"type": "machine"})
                    elif kind == "result" and registered:
                        pending_since.pop(msg.get("request_id"), None)
                        self.machine.result(str(msg.get("request_id")), bool(msg.get("ok")), str(msg.get("message") or ""))
                        self.events.put(msg)
                        self.events.put({"type": "machine"})
                    elif kind == "heartbeat_ack":
                        pass
            except (OSError, EOFError, ValueError) as exc:
                self.machine.disconnect(str(exc) or "Verbindung weg")
                self.events.put({"type": "machine"})
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self.change.wait(2)


def load_settings(path: Path) -> dict[str, Any]:
    data = load_json_if_exists(path, default_settings())
    merged = default_settings()
    if isinstance(data, dict):
        merged.update(data)
    return merged
