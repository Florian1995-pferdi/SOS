"""Client-Zustandsmaschine ohne Oberfläche."""
from __future__ import annotations

from typing import Any

STATES = ("UNCONFIGURED", "CONNECTING", "READY", "DEGRADED", "ALARM", "SEND_UNCONFIRMED")


class ClientMachine:
    def __init__(self) -> None:
        self.state = "UNCONFIGURED"
        self.configured = False
        self.connected = False
        self.system_state = "GESTÖRT"
        self.revision = -1
        self.roster: list[dict[str, Any]] = []
        self.active: dict[str, dict[str, Any]] = {}
        self.room = ""
        self.role = ""
        self.client_id = ""
        self.required_present = 0
        self.required_total = 0
        self.pending_request: str | None = None
        self.pending_kind: str | None = None
        self.last_error = ""
        self.stale_view = False
        self.server_time = ""

    def configure(self, ready: bool, room: str = "") -> None:
        self.configured = ready
        if room:
            self.room = room
        if not ready:
            self.state = "UNCONFIGURED"
            self.connected = False
            return
        if not self.connected:
            self.state = "CONNECTING"

    def connecting(self) -> None:
        if self.configured:
            self.state = "CONNECTING"
            self.connected = False

    def welcome(self, msg: dict[str, Any]) -> None:
        self.client_id = str(msg.get("client_id") or self.client_id)
        self.room = str(msg.get("room") or self.room)
        self.role = str(msg.get("role") or self.role)
        self.connected = True
        self.stale_view = False
        self.last_error = ""
        self._recompute()

    def apply_state(self, snap: dict[str, Any]) -> bool:
        revision = int(snap.get("revision") or 0)
        if revision < self.revision:
            return False
        self.revision = revision
        self.system_state = str(snap.get("system_state") or "GESTÖRT")
        self.roster = list(snap.get("roster") or [])
        self.active = {item["id"]: item for item in snap.get("active") or [] if item.get("id")}
        self.required_present = int(snap.get("required_present") or 0)
        self.required_total = int(snap.get("required_total") or 0)
        self.server_time = str(snap.get("server_time") or "")
        self.connected = True
        self.stale_view = False
        if self.state != "SEND_UNCONFIRMED":
            self.last_error = ""
        if self.pending_kind == "alarm" and self.pending_request in self.active:
            self.pending_request = None
            self.pending_kind = None
        self._recompute()
        return True

    def begin_send(self, kind: str, request_id: str) -> bool:
        if not self.connected or not self.configured:
            self.last_error = "Keine Serververbindung – Ersatzalarmweg nutzen"
            if self.active:
                self.state = "ALARM"
            elif self.configured:
                self.state = "DEGRADED"
            return False
        self.pending_kind = kind
        self.pending_request = request_id
        if kind == "alarm":
            self.state = "SEND_UNCONFIRMED"
        return True

    def result(self, request_id: str, ok: bool, message: str) -> None:
        if request_id != self.pending_request:
            return
        kind = self.pending_kind
        self.pending_request = None
        self.pending_kind = None
        if not ok:
            self.last_error = message or "Aktion abgelehnt"
            if kind == "alarm":
                self.state = "SEND_UNCONFIRMED"
                self.last_error = "Übertragung unklar – Ersatzalarmweg nutzen" if not message else message
            self._recompute()
            if kind == "alarm" and not ok:
                self.state = "SEND_UNCONFIRMED"
            return
        self.last_error = ""
        self._recompute()

    def send_timeout(self) -> None:
        if not self.pending_request:
            return
        self.last_error = "Übertragung unklar – Ersatzalarmweg nutzen"
        if self.pending_kind == "alarm":
            self.state = "SEND_UNCONFIRMED"
        self.pending_request = None
        self.pending_kind = None

    def disconnect(self, reason: str = "Verbindung weg") -> None:
        self.connected = False
        self.stale_view = bool(self.active)
        self.last_error = reason
        if self.pending_kind == "alarm":
            self.state = "SEND_UNCONFIRMED"
            self.last_error = "Übertragung unklar – Ersatzalarmweg nutzen"
            return
        if not self.configured:
            self.state = "UNCONFIGURED"
            return
        self.state = "DEGRADED" if not self.active else "ALARM"

    def can_ack(self, alarm_id: str) -> bool:
        alarm = self.active.get(alarm_id)
        if not alarm or not self.connected:
            return False
        if alarm.get("source_id") == self.client_id:
            return True
        if self.role != "empfang":
            return False
        origin = next((row for row in self.roster if row.get("client_id") == alarm.get("source_id")), None)
        if origin is None:
            return True
        return origin.get("presence") in ("MISSING", "UNPAIRED")

    def missing_required_rooms(self) -> list[str]:
        return [
            row["room"]
            for row in self.roster
            if row.get("required") and row.get("presence") != "PRESENT"
        ]

    def _recompute(self) -> None:
        if not self.configured:
            self.state = "UNCONFIGURED"
            return
        if not self.connected:
            self.state = "CONNECTING" if self.state == "CONNECTING" else "DEGRADED"
            if self.active:
                self.state = "ALARM"
            return
        if self.pending_kind == "alarm":
            self.state = "SEND_UNCONFIRMED"
            return
        if self.active or self.system_state == "ALARM":
            self.state = "ALARM"
            return
        if self.system_state == "BEREIT":
            self.state = "READY"
            return
        self.state = "DEGRADED"
