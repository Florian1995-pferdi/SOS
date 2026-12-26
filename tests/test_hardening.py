"""Hash-Speicherung, Dateirechte und TLS mit hinterlegter Server-Identität."""
from __future__ import annotations

import json
import os
import queue
import socket
import stat
import tempfile
import time
import unittest
from pathlib import Path

from praxisnotruf.backup import backup_state, restore_state
from praxisnotruf.client_net import ClientNetwork, load_settings
from praxisnotruf.client_state import ClientMachine
from praxisnotruf.protocol import Wire
from praxisnotruf.tlsutil import cert_fingerprint, client_context
from tests.helpers import ServiceFixture


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class HashStorageTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture()

    def tearDown(self):
        self.fx.cleanup()

    def test_token_stored_only_as_hash_and_state_is_private(self):
        peer = self.fx.pair("Behandlung 1")
        state_path = self.fx.data_dir / "state.json"
        raw = state_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        stored = data["clients"][peer.client_id]
        self.assertIn("token_hash", stored)
        self.assertNotIn("token", stored)
        self.assertNotIn(peer.token, raw)
        self.assertEqual(_mode(state_path), 0o600)
        self.assertNotEqual(stored["token_hash"], peer.token)
        self.assertEqual(len(stored["token_hash"]), 64)


class TlsPinTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture(tls_enabled=True)

    def tearDown(self):
        self.fx.cleanup()

    def _tls_socket(self):
        raw = socket.create_connection(("127.0.0.1", self.fx.port), timeout=3)
        sock = client_context().wrap_socket(raw, server_hostname="127.0.0.1")
        der = sock.getpeercert(binary_form=True) or b""
        return sock, cert_fingerprint(der)

    def test_tls_handshake_returns_pinned_identity(self):
        sock, fingerprint = self._tls_socket()
        try:
            self.assertEqual(fingerprint, self.fx.runtime.fingerprint)
            self.assertEqual(len(fingerprint), 64)
            code = self.fx.pair_code("Behandlung 1")
            wire = Wire(sock)
            wire.send({
                "type": "hello",
                "protocol": 2,
                "room": "Behandlung 1",
                "pairing_code": code,
            })
            welcome = None
            end = time.time() + 3
            while time.time() < end:
                msg = wire.recv()
                if msg and msg.get("type") in ("welcome", "error"):
                    welcome = msg
                    break
            self.assertIsNotNone(welcome)
            self.assertEqual(welcome["type"], "welcome")
            self.assertEqual(welcome.get("server_fingerprint"), fingerprint)
            key_path = self.fx.data_dir / "server.key"
            self.assertTrue(key_path.exists())
            self.assertEqual(_mode(key_path), 0o600)
        finally:
            sock.close()

    def test_plain_tcp_cannot_speak_protocol_when_tls_required(self):
        raw = socket.create_connection(("127.0.0.1", self.fx.port), timeout=2)
        try:
            raw.settimeout(1)
            raw.sendall(b'{"type":"hello","protocol":2,"room":"Labor"}\n')
            data = raw.recv(64)
            self.assertFalse(data.startswith(b"{"))
        except OSError:
            pass
        finally:
            raw.close()

    def test_client_rejects_wrong_pinned_identity(self):
        settings_dir = Path(tempfile.mkdtemp())
        path = settings_dir / "client_settings.json"
        code = self.fx.pair_code("Behandlung 1")
        cfg = load_settings(path)
        cfg.update(
            server_host="127.0.0.1",
            server_port=self.fx.port,
            http_port=self.fx.http_port,
            room="Behandlung 1",
            pairing_code=code,
            tls=True,
        )
        events: queue.Queue = queue.Queue()
        machine = ClientMachine()
        net = ClientNetwork(cfg, events, machine, path)
        net.start()
        deadline = time.time() + 5
        paired = False
        while time.time() < deadline:
            try:
                event = events.get(timeout=0.2)
            except queue.Empty:
                continue
            if event.get("type") == "welcome":
                paired = True
                break
        self.assertTrue(paired)
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored.get("server_fingerprint"), self.fx.runtime.fingerprint)
        self.assertEqual(_mode(path), 0o600)
        net.stop.set()
        net.change.set()
        net.join(timeout=3)

        stored["server_fingerprint"] = "0" * 64
        path.write_text(json.dumps(stored), encoding="utf-8")
        machine2 = ClientMachine()
        events2: queue.Queue = queue.Queue()
        net2 = ClientNetwork(stored, events2, machine2, path)
        net2.start()
        time.sleep(1.5)
        self.assertFalse(machine2.connected)
        self.assertIn("Identität", machine2.last_error)
        net2.stop.set()
        net2.change.set()
        net2.join(timeout=3)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture()

    def tearDown(self):
        self.fx.cleanup()

    def test_backup_and_restore_roundtrip(self):
        peer = self.fx.pair("Empfang")
        out = Path(self.fx.folder) / "backups"
        folder = backup_state(self.fx.data_dir, self.fx.config_path, out)
        self.assertTrue((folder / "state.json").exists())
        self.assertTrue((folder / "roster.json").exists())
        self.assertEqual(_mode(folder / "state.json"), 0o600)
        self.fx.service.unpair("Empfang")
        restore_state(self.fx.data_dir, self.fx.config_path, folder)
        data = json.loads((self.fx.data_dir / "state.json").read_text(encoding="utf-8"))
        self.assertIn(peer.client_id, data["clients"])
        self.assertNotIn(peer.token, json.dumps(data))


if __name__ == "__main__":
    unittest.main()
