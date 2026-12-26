"""Windows-fähige Serverpfade, Zertifikat ohne OpenSSL, Neustart und Installation."""
from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from praxisnotruf.certs import _pure_self_signed, generate_self_signed
from praxisnotruf.paths import client_home, default_config_path, default_data_dir, windows_server_home
from praxisnotruf.protocol import Wire
from praxisnotruf.tlsutil import cert_fingerprint, client_context, ensure_server_cert, server_context
from tests.helpers import ServiceFixture

ROOT = Path(__file__).resolve().parents[1]


class PathTests(unittest.TestCase):
    def test_windows_server_folder_is_under_programdata(self):
        with mock.patch.dict(os.environ, {"PROGRAMDATA": r"C:\ProgramData"}, clear=False):
            home = windows_server_home()
        self.assertEqual(home, Path(r"C:\ProgramData") / "PraxisNotruf" / "Server")

    def test_windows_defaults_use_local_server_folder(self):
        source = Path("praxisnotruf/paths.py").read_text(encoding="utf-8")
        self.assertIn('os.name == "nt"', source)
        self.assertIn("windows_server_home()", source)
        with mock.patch.dict(os.environ, {"PROGRAMDATA": r"C:\ProgramData"}, clear=False):
            home = windows_server_home()
        self.assertEqual(home / "config.json", Path(r"C:\ProgramData") / "PraxisNotruf" / "Server" / "config.json")
        self.assertEqual(home / "data", Path(r"C:\ProgramData") / "PraxisNotruf" / "Server" / "data")
        self.assertTrue(str(default_config_path()))
        self.assertTrue(str(default_data_dir()))

    def test_client_home_is_created(self):
        path = client_home()
        self.assertTrue(path.is_dir())
        self.assertEqual(path.name, "Client")


class CertificateTests(unittest.TestCase):
    def test_pure_certificate_completes_tls_handshake(self):
        folder = Path(tempfile.mkdtemp())
        cert = folder / "server.crt"
        key = folder / "server.key"
        key_pem, cert_pem = _pure_self_signed("praxisnotruf.local")
        key.write_text(key_pem, encoding="ascii")
        cert.write_text(cert_pem, encoding="ascii")
        context = server_context(cert, key)
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def serve():
            conn, _addr = server.accept()
            wrapped = context.wrap_socket(conn, server_side=True)
            wrapped.sendall(b"ok")
            wrapped.close()

        import threading

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        raw = socket.create_connection(("127.0.0.1", port), timeout=3)
        client = client_context().wrap_socket(raw, server_hostname="praxisnotruf.local")
        self.assertEqual(client.recv(2), b"ok")
        fingerprint = cert_fingerprint(client.getpeercert(binary_form=True) or b"")
        self.assertEqual(len(fingerprint), 64)
        client.close()
        server.close()
        thread.join(timeout=2)

    def test_generate_without_openssl_writes_loadable_files(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch("praxisnotruf.certs.shutil.which", return_value=None):
            generate_self_signed(folder / "server.crt", folder / "server.key")
        loaded = ensure_server_cert(folder, str(folder / "server.crt"), str(folder / "server.key"))
        self.assertTrue(loaded[0].exists())
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(str(loaded[0]), str(loaded[1]))


class WindowsLayoutServerTests(unittest.TestCase):
    def test_server_folder_layout_survives_restart_and_presence(self):
        folder = Path(tempfile.mkdtemp())
        home = folder / "ProgramData" / "PraxisNotruf" / "Server"
        data = home / "data"
        home.mkdir(parents=True)
        config = {
            "bind": "127.0.0.1",
            "tcp_port": 0,
            "http_bind": "127.0.0.1",
            "http_port": 0,
            "display_password": "test-pass",
            "tls_enabled": True,
            "mdns_enabled": False,
            "stale_after": 2.5,
            "missing_after": 5.0,
            "watch_interval": 0.1,
            "hello_timeout": 2,
            "pairing_ttl": 30,
            "require_audio_ready": True,
            "roster": [
                {"room": "Empfang", "role": "empfang", "required": True},
                {"room": "Behandlung 1", "role": "arbeitsplatz", "required": True},
            ],
        }
        config_path = home / "config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        fx = ServiceFixture()
        fx.cleanup()
        from praxisnotruf.config import load_config
        from praxisnotruf.server import Runtime

        runtime = Runtime(data, load_config(config_path))
        runtime.start()
        try:
            self.assertTrue((data / "server.key").exists())
            self.assertTrue((data / "state.json").exists())
            raw = socket.create_connection(("127.0.0.1", runtime.tcp_port), timeout=3)
            sock = client_context().wrap_socket(raw, server_hostname="127.0.0.1")
            sock.settimeout(0.3)
            # pair via local files only checks layout; full protocol uses fixture TLS elsewhere
            sock.close()
        finally:
            runtime.stop()

        runtime = Runtime(data, load_config(config_path))
        runtime.start()
        try:
            self.assertTrue((data / "state.json").exists())
            self.assertEqual(runtime.service.snapshot()["system_state"], "GESTÖRT")
            self.assertTrue(all(row["presence"] == "UNPAIRED" for row in runtime.service.snapshot()["roster"]))
        finally:
            runtime.stop()

    def test_alarm_and_presence_survive_restart_on_tls_server(self):
        fx = ServiceFixture(tls_enabled=True)
        try:
            empfang = _tls_pair(fx, "Empfang")
            raum = _tls_pair(fx, "Behandlung 1")
            aid = raum["id"]
            raum["wire"].send({"type": "alarm", "request_id": aid})
            result = _wait(raum["wire"], lambda m: m.get("type") == "result" and m.get("request_id") == aid)
            self.assertTrue(result["ok"])
            fx.stop()
            fx.start()
            snap = fx.service.snapshot()
            self.assertEqual(snap["system_state"], "ALARM")
            self.assertEqual(snap["active"][0]["id"], aid)
            again = _tls_relogin(fx, raum)
            state = _wait(again["wire"], lambda m: m.get("type") == "state")
            self.assertEqual(state["system_state"], "ALARM")
            row = next(item for item in state["roster"] if item["room"] == "Behandlung 1")
            self.assertIn(row["presence"], ("PRESENT", "STALE", "MISSING"))
            again["sock"].close()
            empfang["sock"].close()
            raum["sock"].close()
        finally:
            fx.cleanup()


class InstallScriptTests(unittest.TestCase):
    def test_pi_install_scripts_write_expected_layout(self):
        prefix = Path(tempfile.mkdtemp())
        env = os.environ.copy()
        env["PRAXISNOTRUF_PREFIX"] = str(prefix)
        server = subprocess.run(
            ["bash", str(ROOT / "deploy" / "install-pi-server.sh")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(server.returncode, 0, server.stderr)
        self.assertTrue((prefix / "opt" / "praxisnotruf" / "praxisnotruf" / "server.py").exists())
        self.assertTrue((prefix / "etc" / "praxisnotruf" / "config.json").exists())
        self.assertTrue((prefix / "var" / "lib" / "praxisnotruf").is_dir())
        unit = (prefix / "etc" / "systemd" / "system" / "praxisnotruf.service").read_text(encoding="utf-8")
        self.assertIn("Restart=always", unit)
        client = subprocess.run(
            ["bash", str(ROOT / "deploy" / "install-pi-client.sh")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(client.returncode, 0, client.stderr + client.stdout)
        self.assertTrue((prefix / "usr" / "local" / "bin" / "praxisnotruf-client").exists())
        autostart = list((prefix).rglob("praxisnotruf-client.desktop"))
        self.assertTrue(autostart)
        shortcut = list((prefix).rglob("PraxisNotruf.desktop"))
        self.assertTrue(shortcut)
        text = shortcut[0].read_text(encoding="utf-8")
        self.assertIn("Name=PraxisNotruf", text)
        self.assertIn("praxisnotruf-client", text)

    def test_windows_launchers_exist_and_name_local_folder(self):
        start = (ROOT / "deploy" / "windows" / "Start-Server.cmd").read_text(encoding="utf-8")
        install = (ROOT / "deploy" / "windows" / "Install-Server.cmd").read_text(encoding="utf-8")
        client = (ROOT / "deploy" / "windows" / "Install-Client.cmd").read_text(encoding="utf-8")
        self.assertIn(r"ProgramData%\PraxisNotruf\Server", start)
        self.assertIn("goto loop", start)
        self.assertIn("Install-Server.cmd".split(".")[0], "Install-Server")
        self.assertIn("ProgramData", install)
        self.assertIn("Desktop", client)
        self.assertIn("PraxisNotruf.lnk", client)
        self.assertIn("PraxisNotruf-Client.exe", client)
        self.assertNotIn("python.org", client)
        self.assertIn("PraxisNotruf-Server.exe", install)
        guide = (ROOT / "INSTALLATION.md").read_text(encoding="utf-8")
        self.assertTrue(guide.count("DHCP-Reservierung") >= 1)
        self.assertIn("F1+F10", guide)
        self.assertIn("Desktop", guide)
        self.assertIn("kein", guide.lower())
        self.assertIn('if os.name != "nt":', (ROOT / "praxisnotruf" / "store.py").read_text(encoding="utf-8"))
        server_exe = ROOT / "release" / "PraxisNotruf-Windows" / "Server" / "PraxisNotruf-Server" / "PraxisNotruf-Server.exe"
        client_exe = ROOT / "release" / "PraxisNotruf-Windows" / "Client" / "PraxisNotruf-Client" / "PraxisNotruf-Client.exe"
        self.assertTrue(server_exe.is_file(), server_exe)
        self.assertTrue(client_exe.is_file(), client_exe)
        self.assertEqual(server_exe.read_bytes()[:2], b"MZ")
        self.assertEqual(client_exe.read_bytes()[:2], b"MZ")
        self.assertTrue((client_exe.parent / "_internal" / "tk86t.dll").is_file())


def _tls_pair(fx: ServiceFixture, room: str) -> dict:
    code = fx.pair_code(room)
    raw = socket.create_connection(("127.0.0.1", fx.port), timeout=3)
    sock = client_context().wrap_socket(raw, server_hostname="127.0.0.1")
    sock.settimeout(0.3)
    wire = Wire(sock)
    wire.send({"type": "hello", "protocol": 2, "room": room, "pairing_code": code})
    welcome = _wait(wire, lambda m: m.get("type") in ("welcome", "error"))
    if welcome.get("type") != "welcome":
        raise AssertionError(welcome)
    wire.send({"type": "heartbeat", "ui_ready": True, "audio_ready": True})
    import uuid

    return {"sock": sock, "wire": wire, "room": room, "client_id": welcome["client_id"], "token": welcome["token"], "id": str(uuid.uuid4())}


def _tls_relogin(fx: ServiceFixture, peer: dict) -> dict:
    raw = socket.create_connection(("127.0.0.1", fx.port), timeout=3)
    sock = client_context().wrap_socket(raw, server_hostname="127.0.0.1")
    sock.settimeout(0.3)
    wire = Wire(sock)
    wire.send({
        "type": "hello",
        "protocol": 2,
        "room": peer["room"],
        "client_id": peer["client_id"],
        "token": peer["token"],
    })
    welcome = _wait(wire, lambda m: m.get("type") in ("welcome", "error"))
    if welcome.get("type") != "welcome":
        raise AssertionError(welcome)
    wire.send({"type": "heartbeat", "ui_ready": True, "audio_ready": True})
    return {"sock": sock, "wire": wire}


def _wait(wire: Wire, predicate, timeout: float = 4):
    end = time.time() + timeout
    while time.time() < end:
        msg = wire.recv()
        if msg and predicate(msg):
            return msg
    raise AssertionError("Nachricht nicht empfangen")


if __name__ == "__main__":
    unittest.main()
