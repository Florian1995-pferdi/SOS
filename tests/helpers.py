"""Gemeinsame Testhilfen für den Protokoll-2-Dienst."""
from __future__ import annotations

import json
import socket
import tempfile
import time
import uuid
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

from praxisnotruf.config import load_config, write_example_config
from praxisnotruf.protocol import Wire
from praxisnotruf.server import Runtime

ROSTER = [
    {"room": "Empfang", "role": "empfang", "required": True},
    {"room": "Behandlung 1", "role": "arbeitsplatz", "required": True},
    {"room": "Labor", "role": "arbeitsplatz", "required": False},
]


def make_config(folder: Path, **overrides) -> Path:
    path = Path(folder) / "config.json"
    write_example_config(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update({
        "bind": "127.0.0.1",
        "tcp_port": 0,
        "http_bind": "127.0.0.1",
        "http_port": 0,
        "stale_after": 2.5,
        "missing_after": 5.0,
        "watch_interval": 0.1,
        "hello_timeout": 2,
        "pairing_ttl": 30,
        "require_audio_ready": True,
        "display_password": "test-pass",
        "tls_enabled": False,
        "mdns_enabled": False,
        "roster": ROSTER,
    })
    data.update(overrides)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class Peer:
    def __init__(self, port: int, hello: dict):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.sock.settimeout(0.2)
        self.wire = Wire(self.sock)
        self.wire.send(hello)
        self.client_id = hello.get("client_id")
        self.token = hello.get("token")
        self.room = hello.get("room")

    def receive(self, predicate, timeout=4):
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            message = self.wire.recv()
            if message and predicate(message):
                return message
        raise AssertionError("Nachricht nicht empfangen")

    def welcome(self):
        msg = self.receive(lambda m: m.get("type") in ("welcome", "error"))
        if msg["type"] == "error":
            raise AssertionError(msg.get("message"))
        self.client_id = msg["client_id"]
        if msg.get("token"):
            self.token = msg["token"]
        self.room = msg["room"]
        return msg

    def error(self):
        return self.receive(lambda m: m.get("type") == "error")

    def state(self, predicate, timeout=4):
        return self.receive(lambda m: m.get("type") == "state" and predicate(m), timeout=timeout)

    def heartbeat(self, ui_ready=True, audio_ready=True):
        self.wire.send({
            "type": "heartbeat",
            "client_time": time.time(),
            "ui_ready": ui_ready,
            "audio_ready": audio_ready,
        })
        return self.receive(lambda m: m.get("type") == "heartbeat_ack")

    def request(self, kind, alarm_id=None, **extra):
        req = str(uuid.uuid4())
        payload = {"type": kind, "request_id": req, "alarm_id": alarm_id}
        payload.update(extra)
        self.wire.send(payload)
        return req

    def result(self, req, timeout=4):
        return self.receive(lambda m: m.get("type") == "result" and m.get("request_id") == req, timeout=timeout)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class ServiceFixture:
    def __init__(self, **overrides):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.data_dir = self.folder / "data"
        self.config_path = make_config(self.folder, **overrides)
        self.config = load_config(self.config_path)
        self.peers: list[Peer] = []
        self.runtime: Runtime | None = None
        self.opener = None
        self.start()

    def start(self):
        self.runtime = Runtime(self.data_dir, self.config)
        self.runtime.start()
        self.login()

    def login(self):
        jar = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(jar))
        payload = json.dumps({"password": self.config["display_password"]}).encode("utf-8")
        request = Request(
            f"http://127.0.0.1:{self.http_port}/login",
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        self.opener.open(request, timeout=3).read()

    def stop(self):
        for peer in self.peers:
            peer.close()
        self.peers = []
        if self.runtime is not None:
            self.runtime.stop()
            self.runtime = None

    def cleanup(self):
        self.stop()
        self.temp.cleanup()

    @property
    def port(self) -> int:
        assert self.runtime is not None
        return self.runtime.tcp_port

    @property
    def http_port(self) -> int:
        assert self.runtime is not None
        return self.runtime.http_port

    @property
    def service(self):
        assert self.runtime is not None
        return self.runtime.service

    def pair_code(self, room: str) -> str:
        payload = json.dumps({"room": room}).encode("utf-8")
        request = Request(
            f"http://127.0.0.1:{self.http_port}/pair",
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with self.opener.open(request, timeout=3) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["pairing_code"]

    def pair(self, room: str) -> Peer:
        code = self.pair_code(room)
        peer = Peer(self.port, {
            "type": "hello",
            "protocol": 2,
            "room": room,
            "pairing_code": code,
        })
        self.peers.append(peer)
        peer.welcome()
        peer.state(lambda m: True)
        peer.heartbeat()
        return peer

    def relogin(self, peer: Peer) -> Peer:
        again = Peer(self.port, {
            "type": "hello",
            "protocol": 2,
            "room": peer.room,
            "client_id": peer.client_id,
            "token": peer.token,
        })
        self.peers.append(again)
        again.welcome()
        again.state(lambda m: True)
        again.heartbeat()
        return again

    def raw_hello(self, hello: dict) -> Peer:
        peer = Peer(self.port, hello)
        self.peers.append(peer)
        return peer
