"""Schlichte lokale Statusseite und Health-Endpunkt. Keine taktische Lageanzeige."""
from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlparse

from praxisnotruf.service import AlarmService, ServiceError


class StatusHandler(BaseHTTPRequestHandler):
    service: AlarmService

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._reply(json.dumps(self.service.health(), ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if parsed.path in ("/", "/status", "/index.html"):
            self._reply(self._page().encode("utf-8"), "text/html; charset=utf-8")
            return
        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/pair":
            self.send_error(404)
            return
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            self.send_error(403)
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        room = ""
        if self.headers.get("Content-Type", "").startswith("application/json"):
            try:
                payload = json.loads(raw or "{}")
            except ValueError:
                self._reply(b'{"ok":false,"message":"ungueltig"}', "application/json", 400)
                return
            room = str(payload.get("room") or "")
        else:
            room = (parse_qs(raw).get("room") or [""])[0]
        try:
            issued = self.service.issue_pairing_code(room)
        except ServiceError as exc:
            body = json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False).encode("utf-8")
            self._reply(body, "application/json", 400)
            return
        body = json.dumps({"ok": True, **issued}, ensure_ascii=False).encode("utf-8")
        self._reply(body, "application/json")

    def _page(self) -> str:
        snap = self.service.snapshot()
        health = self.service.health()
        esc = lambda value: html.escape(str(value if value not in (None, "") else "—"))
        rows = "".join(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                esc(row["room"]),
                esc(row["role"]),
                "pflicht" if row["required"] else "optional",
                esc(row["presence"]),
                esc(row["last_seen"]),
            )
            for row in snap["roster"]
        )
        alarms = "".join(
            "<li>{} · {} · Bestätigungen: {}</li>".format(
                esc(alarm["room"]),
                esc(alarm["created_at"]),
                esc(len(alarm.get("confirmations") or [])),
            )
            for alarm in snap["active"]
        ) or "<li>kein aktiver Alarm</li>"
        return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>PraxisNotruf Status</title>
<meta http-equiv="refresh" content="3">
<style>
body{{font:16px sans-serif;margin:24px;color:#182018;background:#f4f6f4}}
table{{border-collapse:collapse;width:100%;background:#fff}}
td,th{{border:1px solid #ccd4cc;padding:8px;text-align:left}}
.lage{{font-size:28px;font-weight:700}}
</style></head>
<body>
<h1>PraxisNotruf</h1>
<p>Lokale Statusseite dieser Ausbaustufe. Keine taktische Lageanzeige.</p>
<p class="lage">Lage: {esc(snap["system_state"])}</p>
<p>Pflichtplätze präsent: {esc(snap["required_present"])} / {esc(snap["required_total"])}</p>
<p>Health: {esc(health["status"])} · Speicher: {esc(health["storage"])} · aktive Alarme: {esc(health["active"])}</p>
<h2>Sollbestand</h2>
<table><thead><tr><th>Raum</th><th>Rolle</th><th>Pflicht</th><th>Präsenz</th><th>Letzter Kontakt</th></tr></thead>
<tbody>{rows}</tbody></table>
<h2>Aktive Alarme</h2>
<ul>{alarms}</ul>
<p>Kopplungscodes erscheinen nicht dauerhaft auf dieser Seite. Erzeugen nur lokal über <code>POST /pair</code>.</p>
</body></html>"""

    def _reply(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)
