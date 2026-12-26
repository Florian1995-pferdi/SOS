"""TCP-Dienst, unabhängiger Präsenzwächter und lokale HTTP-Statusseite."""
from __future__ import annotations

import logging
import queue
import socketserver
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from praxisnotruf.display import DisplayAuth, DisplayHandler, resolve_display_password
from praxisnotruf.mdns import MdnsAnnouncer
from praxisnotruf.protocol import Wire
from praxisnotruf.service import AlarmService, ServiceError
from praxisnotruf.tlsutil import ensure_server_cert, server_context

LOG = logging.getLogger("praxisnotruf")


class ClientHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        service: AlarmService = self.server.service  # type: ignore[attr-defined]
        context = getattr(self.server, "ssl_context", None)
        if context is not None:
            try:
                self.request.settimeout(5)
                self.request = context.wrap_socket(self.request, server_side=True)
            except OSError:
                return
        wire = Wire(self.request)
        self.request.settimeout(0.25)
        session = None
        try:
            deadline = time.monotonic() + service.config["hello_timeout"]
            hello = None
            while time.monotonic() < deadline:
                hello = wire.recv()
                if hello is not None:
                    break
            if hello is None:
                raise ServiceError("Anmeldung abgelaufen")
            session = service.connect(hello)
            while not session.closed.is_set():
                while True:
                    try:
                        message = session.out.get_nowait()
                    except queue.Empty:
                        break
                    wire.send(message)
                incoming = wire.recv()
                if incoming is not None:
                    service.handle(session, incoming)
        except (OSError, EOFError, ValueError, UnicodeError, ServiceError) as exc:
            if session is None:
                try:
                    wire.send({"type": "error", "message": str(exc)[:180]})
                except (OSError, ValueError):
                    pass
            LOG.info("Verbindung beendet: %s", type(exc).__name__)
        finally:
            if session is not None:
                service.disconnect(session)
            try:
                self.request.close()
            except OSError:
                pass


class AlarmTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

class Runtime:
    def __init__(self, data_dir: Path, config: dict[str, Any]):
        self.config = config
        try:
            Path(data_dir).mkdir(parents=True, exist_ok=True)
            Path(data_dir).chmod(0o750)
        except OSError:
            pass
        self.service = AlarmService(data_dir, config)
        self.display_password = resolve_display_password(config, Path(data_dir))
        self.auth = DisplayAuth(self.display_password)
        self.tcp = AlarmTCPServer((config["bind"], config["tcp_port"]), ClientHandler)
        self.tcp.service = self.service
        self.fingerprint = ""
        if config.get("tls_enabled"):
            cert, key, fingerprint = ensure_server_cert(
                Path(data_dir), config.get("tls_cert") or "", config.get("tls_key") or ""
            )
            self.fingerprint = fingerprint
            self.service.server_fingerprint = fingerprint
            self.tcp.ssl_context = server_context(cert, key)
        self.mdns = MdnsAnnouncer() if config.get("mdns_enabled") else None
        handler = type(
            "BoundDisplayHandler",
            (DisplayHandler,),
            {"service": self.service, "auth": self.auth},
        )
        self.http = ThreadingHTTPServer((config["http_bind"], config["http_port"]), handler)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._watch: threading.Thread | None = None

    @property
    def tcp_port(self) -> int:
        return int(self.tcp.server_address[1])

    @property
    def http_port(self) -> int:
        return int(self.http.server_address[1])

    def start(self) -> None:
        self._threads = [
            threading.Thread(target=self.tcp.serve_forever, name="tcp", daemon=True),
            threading.Thread(target=self.http.serve_forever, name="http", daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        self._watch = threading.Thread(target=self._watch_loop, name="presence-watch", daemon=True)
        self._watch.start()
        if self.mdns is not None:
            self.mdns.start()
        LOG.info("Dienst gestartet: TCP %s, Status %s:%s", self.tcp_port, self.config["http_bind"], self.http_port)

    def _watch_loop(self) -> None:
        interval = self.config["watch_interval"]
        while not self._stop.wait(interval):
            try:
                self.service.watch()
            except Exception:
                LOG.exception("Präsenzwächter fehlgeschlagen")

    def stop(self) -> None:
        self._stop.set()
        self.http.shutdown()
        self.tcp.shutdown()
        self.http.server_close()
        self.tcp.server_close()
        if self.mdns is not None:
            self.mdns.close()
        if self._watch is not None:
            self._watch.join(timeout=2)
        LOG.info("Dienst gestoppt")
