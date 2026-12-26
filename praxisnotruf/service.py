"""Zustandsaktor: Registrierung, Präsenz, Alarme, Persistenz, Broadcast."""
from __future__ import annotations

import copy
import hashlib
import hmac
import logging
import queue
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from praxisnotruf import PROTOCOL, __version__
from praxisnotruf.config import normalize_room, room_key
from praxisnotruf.protocol import MAX_ALARMS, MAX_EVENTS, MAX_HISTORY, MAX_PROCESSED, QUEUE_LIMIT
from praxisnotruf.store import load_json, restrict_file, save_json, utcnow

LOG = logging.getLogger("praxisnotruf")


class ServiceError(ValueError):
    pass


class StorageError(OSError):
    pass


def valid_uuid(value: Any) -> bool:
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def secret_equal(plain: str, hashed: str) -> bool:
    if not isinstance(plain, str) or not isinstance(hashed, str):
        return False
    return hmac.compare_digest(hash_secret(plain), hashed)


class Session:
    def __init__(self, client_id: str, room: str):
        self.client_id = client_id
        self.room = room
        self.out: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=QUEUE_LIMIT)
        self.closed = threading.Event()
        self.last_heartbeat = time.monotonic()
        self.ui_ready = True
        self.audio_ready = True

    def post(self, message: dict[str, Any]) -> None:
        try:
            self.out.put_nowait(message)
        except queue.Full:
            self.closed.set()


class AlarmService:
    """Einziger Schreiber von Zustand und Revision."""

    STATE_KEYS = ("revision", "clients", "active", "history", "events", "processed", "pairing")

    def __init__(self, data_dir: Path, config: dict[str, Any]):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.path = self.data_dir / "state.json"
        self.lock = threading.RLock()
        self.sessions: dict[str, Session] = {}
        self.storage_ok = True
        self.storage_error = ""
        self._presence: dict[str, str] = {}
        self._system_state = "GESTÖRT"
        self.server_fingerprint = ""
        self.data = self._load_or_create()
        self._recompute_locked(persist_events=False)
        self._system_state = self._compute_system_state_locked()

    def _empty_state(self) -> dict[str, Any]:
        return {
            "revision": 0,
            "clients": {},
            "active": {},
            "history": [],
            "events": [],
            "processed": {},
            "pairing": None,
        }

    def _load_or_create(self) -> dict[str, Any]:
        if not self.path.exists():
            state = self._empty_state()
            save_json(self.path, state)
            return state
        restrict_file(self.path)
        try:
            data = load_json(self.path)
        except (OSError, ValueError) as exc:
            raise StorageError(f"Zustandsdatei unlesbar: {exc}") from exc
        if not isinstance(data, dict) or not all(key in data for key in self.STATE_KEYS):
            raise StorageError("Ungültige Zustandsdatei; Wiederherstellung aus Sicherung nötig")
        if not isinstance(data["clients"], dict) or not isinstance(data["active"], dict):
            raise StorageError("Ungültige Zustandsdatei; Wiederherstellung aus Sicherung nötig")
        changed = False
        roster = self._roster_by_key()
        for item in data["clients"].values():
            entry = roster.get(room_key(item.get("room", "")))
            if entry is None:
                continue
            if item.get("role") != entry["role"] or item.get("required") != entry["required"]:
                item["role"] = entry["role"]
                item["required"] = entry["required"]
                changed = True
        if changed:
            save_json(self.path, data)
        return data

    def _roster_by_key(self) -> dict[str, dict[str, Any]]:
        return {room_key(item["room"]): item for item in self.config["roster"]}

    def _client_role(self, client: dict[str, Any]) -> str:
        entry = self._roster_by_key().get(room_key(client.get("room", "")))
        if entry is not None:
            return str(entry["role"])
        return str(client.get("role") or "arbeitsplatz")

    def _client_for_room(self, room: str) -> tuple[str, dict[str, Any]] | None:
        key = room_key(room)
        for cid, item in self.data["clients"].items():
            if room_key(item["room"]) == key:
                return cid, item
        return None

    def _append_event(self, candidate: dict[str, Any], kind: str, detail: str) -> None:
        candidate["events"] = ([{"at": utcnow(), "kind": kind, "detail": detail}] + candidate["events"])[:MAX_EVENTS]

    def _commit(self, candidate: dict[str, Any]) -> None:
        try:
            save_json(self.path, candidate)
        except OSError as exc:
            self.storage_ok = False
            self.storage_error = str(exc)
            LOG.exception("Zustand konnte nicht gespeichert werden")
            raise StorageError("Speicherfehler") from exc
        self.data = candidate
        self.storage_ok = True
        self.storage_error = ""

    def _age(self, session: Session) -> float:
        return time.monotonic() - session.last_heartbeat

    def _presence_for(self, entry: dict[str, Any]) -> str:
        found = self._client_for_room(entry["room"])
        if found is None:
            return "UNPAIRED" if entry["required"] else "OPTIONAL_OFF"
        cid, _item = found
        session = self.sessions.get(cid)
        if session is None or session.closed.is_set():
            return "MISSING" if entry["required"] else "OPTIONAL_OFF"
        age = self._age(session)
        if age > self.config["missing_after"]:
            return "MISSING" if entry["required"] else "OPTIONAL_OFF"
        if age > self.config["stale_after"]:
            return "STALE"
        return "PRESENT"

    def _room_ready(self, entry: dict[str, Any], presence: str) -> bool:
        if presence != "PRESENT":
            return False
        if not self.config.get("require_audio_ready", True):
            return True
        found = self._client_for_room(entry["room"])
        if found is None:
            return False
        session = self.sessions.get(found[0])
        if session is None:
            return False
        return bool(session.ui_ready and session.audio_ready)

    def _compute_system_state_locked(self) -> str:
        if self.data["active"]:
            return "ALARM"
        if not self.storage_ok:
            return "GESTÖRT"
        for entry in self.config["roster"]:
            if not entry["required"]:
                continue
            presence = self._presence_for(entry)
            if not self._room_ready(entry, presence):
                return "GESTÖRT"
        return "BEREIT"

    def _roster_snapshot_locked(self) -> list[dict[str, Any]]:
        rows = []
        for entry in self.config["roster"]:
            found = self._client_for_room(entry["room"])
            presence = self._presence_for(entry)
            last_seen = ""
            audio_ready = False
            ui_ready = False
            client_id = None
            if found is not None:
                client_id, item = found
                last_seen = item.get("last_seen") or ""
                session = self.sessions.get(client_id)
                if session is not None and not session.closed.is_set():
                    audio_ready = session.audio_ready
                    ui_ready = session.ui_ready
            rows.append({
                "room": entry["room"],
                "role": entry["role"],
                "required": entry["required"],
                "client_id": client_id,
                "presence": presence,
                "last_seen": last_seen,
                "audio_ready": audio_ready,
                "ui_ready": ui_ready,
            })
        return rows

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict[str, Any]:
        roster = self._roster_snapshot_locked()
        required = [row for row in roster if row["required"]]
        present = sum(1 for row in required if row["presence"] == "PRESENT")
        present_rows = [row for row in roster if row["presence"] in ("PRESENT", "STALE") and row["client_id"]]
        active = []
        for alarm in self.data["active"].values():
            item = copy.deepcopy(alarm)
            delivered = set(item.get("delivered_by") or [])
            seen_rooms = [row["room"] for row in present_rows if row["client_id"] in delivered]
            missing_rooms = [row["room"] for row in present_rows if row["client_id"] not in delivered]
            item["seen_count"] = len(seen_rooms)
            item["present_count"] = len(present_rows)
            item["seen_rooms"] = seen_rooms
            item["missing_delivery"] = missing_rooms
            active.append(item)
        return {
            "type": "state",
            "protocol": PROTOCOL,
            "revision": self.data["revision"],
            "system_state": self._compute_system_state_locked(),
            "server_time": utcnow(),
            "roster": roster,
            "required_present": present,
            "required_total": len(required),
            "active": active,
        }

    def display_state(self) -> dict[str, Any]:
        with self.lock:
            snap = self._snapshot_locked()
            snap["history"] = copy.deepcopy(self.data["history"][:20])
            snap["events"] = copy.deepcopy(self.data["events"][:30])
            return snap

    def public_roster(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = []
            for entry in self.config["roster"]:
                rows.append({
                    "room": entry["room"],
                    "role": entry["role"],
                    "required": entry["required"],
                    "paired": self._client_for_room(entry["room"]) is not None,
                })
            return rows

    def unpair(self, room: str) -> None:
        room = normalize_room(room)
        with self.lock:
            found = self._client_for_room(room)
            if found is None:
                raise ServiceError("Raum ist nicht gekoppelt")
            cid, item = found
            session = self.sessions.get(cid)
            if session is not None:
                self._drop_session_locked(session, reason="unpair")
            candidate = copy.deepcopy(self.data)
            candidate["clients"].pop(cid, None)
            self._append_event(candidate, "unpair", f"{item['room']} gelöst")
            self._commit(candidate)
            self._recompute_locked(persist_events=True)
            self.data["revision"] += 1
            try:
                self._commit(copy.deepcopy(self.data))
            except StorageError:
                pass
            self.publish()
            LOG.info("Gelöst: %s", item["room"])

    def health(self) -> dict[str, Any]:
        with self.lock:
            roster = self._roster_snapshot_locked()
            counts = {name: 0 for name in ("PRESENT", "STALE", "MISSING", "UNPAIRED", "OPTIONAL_OFF")}
            for row in roster:
                counts[row["presence"]] = counts.get(row["presence"], 0) + 1
            state = self._compute_system_state_locked()
            status = "ok"
            if not self.storage_ok:
                status = "error"
            elif state == "ALARM":
                status = "alarm"
            elif state == "GESTÖRT":
                status = "degraded"
            return {
                "status": status,
                "service": "praxisnotruf",
                "version": __version__,
                "protocol": PROTOCOL,
                "system_state": state,
                "storage": "ok" if self.storage_ok else "error",
                "active": len(self.data["active"]),
                "present": counts["PRESENT"],
                "stale": counts["STALE"],
                "missing": counts["MISSING"],
                "unpaired": counts["UNPAIRED"],
                "optional_off": counts["OPTIONAL_OFF"],
            }

    def publish(self) -> None:
        snapshot = self._snapshot_locked()
        for session in list(self.sessions.values()):
            session.post(snapshot)

    def _recompute_locked(self, persist_events: bool) -> bool:
        changed = False
        events: list[tuple[str, str]] = []
        current: dict[str, str] = {}
        for entry in self.config["roster"]:
            presence = self._presence_for(entry)
            current[entry["room"]] = presence
            previous = self._presence.get(entry["room"])
            if previous != presence:
                changed = True
                if previous in ("PRESENT", "STALE") and presence in ("MISSING", "OPTIONAL_OFF"):
                    events.append(("presence", f"{entry['room']}: {previous} → {presence}"))
                elif previous in ("MISSING", "UNPAIRED", "OPTIONAL_OFF", "STALE", None) and presence == "PRESENT":
                    events.append(("presence", f"{entry['room']}: {previous or 'START'} → PRESENT"))
                elif previous is not None:
                    events.append(("presence", f"{entry['room']}: {previous} → {presence}"))
        system_state = self._compute_system_state_locked()
        if system_state != self._system_state:
            changed = True
            events.append(("system", f"{self._system_state} → {system_state}"))
        self._presence = current
        self._system_state = system_state
        if persist_events and events:
            candidate = copy.deepcopy(self.data)
            for kind, detail in events:
                self._append_event(candidate, kind, detail)
                LOG.info("%s %s", kind, detail)
            try:
                self._commit(candidate)
            except StorageError:
                LOG.error("Präsenzereignis konnte nicht gespeichert werden")
        return changed

    def watch(self) -> None:
        """Heartbeat-Wächter. Läuft unabhängig von der Statusseite."""
        with self.lock:
            timed_out: list[Session] = []
            for session in list(self.sessions.values()):
                if session.closed.is_set() or self._age(session) > self.config["missing_after"]:
                    timed_out.append(session)
            for session in timed_out:
                self._drop_session_locked(session, reason="timeout")
            if self._recompute_locked(persist_events=True):
                self.data["revision"] += 1
                try:
                    candidate = copy.deepcopy(self.data)
                    self._commit(candidate)
                except StorageError:
                    pass
                self.publish()

    def _drop_session_locked(self, session: Session, reason: str) -> None:
        if self.sessions.get(session.client_id) is not session:
            return
        session.closed.set()
        self.sessions.pop(session.client_id, None)
        candidate = copy.deepcopy(self.data)
        if session.client_id in candidate["clients"]:
            candidate["clients"][session.client_id]["last_seen"] = utcnow()
            try:
                self._commit(candidate)
            except StorageError:
                LOG.error("Letzter Kontakt konnte nicht gespeichert werden")
        LOG.info("Sitzung beendet (%s): %s", reason, session.room)

    def issue_pairing_code(self, room: str) -> dict[str, Any]:
        room = normalize_room(room)
        with self.lock:
            entry = self._roster_by_key().get(room_key(room))
            if entry is None:
                raise ServiceError("Raum steht nicht im Sollbestand")
            if self._client_for_room(entry["room"]) is not None:
                raise ServiceError("Raum ist bereits gekoppelt")
            code = secrets.token_hex(4)
            expires = time.time() + self.config["pairing_ttl"]
            candidate = copy.deepcopy(self.data)
            candidate["pairing"] = {
                "room": entry["room"],
                "code_hash": hash_secret(code),
                "expires_at": expires,
            }
            self._append_event(candidate, "pairing", f"Kopplungscode für {entry['room']} erzeugt")
            self._commit(candidate)
            LOG.info("Kopplungscode für %s erzeugt", entry["room"])
            return {"room": entry["room"], "pairing_code": code, "expires_in": self.config["pairing_ttl"]}

    def connect(self, msg: dict[str, Any]) -> Session:
        if msg.get("type") != "hello" or msg.get("protocol") != PROTOCOL:
            raise ServiceError("Inkompatibles Protokoll")
        room = normalize_room(msg.get("room"))
        with self.lock:
            if msg.get("client_id") and msg.get("token") and not msg.get("pairing_code"):
                return self._relogin_locked(msg)
            return self._pair_locked(msg, room)

    def _pair_locked(self, msg: dict[str, Any], room: str) -> Session:
        code = msg.get("pairing_code")
        if not room:
            raise ServiceError("Raumname fehlt")
        if not isinstance(code, str) or not code:
            raise ServiceError("Kopplungscode fehlt")
        entry = self._roster_by_key().get(room_key(room))
        if entry is None:
            raise ServiceError("Raum steht nicht im Sollbestand")
        if self._client_for_room(entry["room"]) is not None:
            raise ServiceError("Raumname bereits vergeben")
        pairing = self.data.get("pairing")
        if not pairing or room_key(pairing.get("room", "")) != room_key(entry["room"]):
            raise ServiceError("Kopplungscode ungültig")
        if time.time() > float(pairing.get("expires_at") or 0):
            raise ServiceError("Kopplungscode abgelaufen")
        if not secret_equal(code, pairing.get("code_hash", "")):
            raise ServiceError("Kopplungscode ungültig")
        client_id = str(uuid.uuid4())
        token = secrets.token_hex(32)
        candidate = copy.deepcopy(self.data)
        candidate["clients"][client_id] = {
            "room": entry["room"],
            "role": entry["role"],
            "required": entry["required"],
            "token_hash": hash_secret(token),
            "paired_at": utcnow(),
            "last_seen": utcnow(),
        }
        candidate["pairing"] = None
        self._append_event(candidate, "pair", f"{entry['room']} gekoppelt")
        self._commit(candidate)
        session = Session(client_id, entry["room"])
        self.sessions[client_id] = session
        session.post({
            "type": "welcome",
            "protocol": PROTOCOL,
            "version": __version__,
            "client_id": client_id,
            "token": token,
            "room": entry["room"],
            "role": entry["role"],
            "required": entry["required"],
            "server_time": utcnow(),
            "revision": self.data["revision"],
            "server_fingerprint": self.server_fingerprint,
        })
        self._recompute_locked(persist_events=True)
        self.data["revision"] += 1
        try:
            self._commit(copy.deepcopy(self.data))
        except StorageError:
            pass
        self.publish()
        LOG.info("Gekoppelt: %s", entry["room"])
        return session

    def _relogin_locked(self, msg: dict[str, Any]) -> Session:
        cid, token = msg.get("client_id"), msg.get("token")
        if not valid_uuid(cid) or not isinstance(token, str) or not 32 <= len(token) <= 128:
            raise ServiceError("Ungültige Client-Anmeldung")
        known = self.data["clients"].get(cid)
        if known is None:
            raise ServiceError("Unbekannter Client")
        if not secret_equal(token, known.get("token_hash", "")):
            raise ServiceError("Client-Schlüssel ungültig")
        if cid in self.sessions and not self.sessions[cid].closed.is_set():
            raise ServiceError("Client ist bereits verbunden; zweite Instanz schließen")
        session = Session(cid, known["room"])
        self.sessions[cid] = session
        candidate = copy.deepcopy(self.data)
        candidate["clients"][cid]["last_seen"] = utcnow()
        self._commit(candidate)
        session.post({
            "type": "welcome",
            "protocol": PROTOCOL,
            "version": __version__,
            "client_id": cid,
            "room": known["room"],
            "role": self._client_role(known),
            "required": known["required"],
            "server_time": utcnow(),
            "revision": self.data["revision"],
            "server_fingerprint": self.server_fingerprint,
        })
        self._recompute_locked(persist_events=True)
        self.data["revision"] += 1
        try:
            self._commit(copy.deepcopy(self.data))
        except StorageError:
            pass
        self.publish()
        LOG.info("Wiederverbunden: %s", known["room"])
        return session

    def disconnect(self, session: Session) -> None:
        with self.lock:
            self._drop_session_locked(session, reason="disconnect")
            if self._recompute_locked(persist_events=True):
                self.data["revision"] += 1
                try:
                    self._commit(copy.deepcopy(self.data))
                except StorageError:
                    pass
                self.publish()

    def handle(self, session: Session, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "heartbeat":
            self._heartbeat(session, msg)
            return
        if kind == "delivered":
            self._delivered(session, msg)
            return
        req = msg.get("request_id")
        if kind in ("alarm", "confirm", "ack"):
            if not valid_uuid(req):
                raise ServiceError("Ungültige Anfrage-ID")
            self._action(session, msg, req)
            return
        raise ServiceError("Unbekannte Nachricht")

    def _heartbeat(self, session: Session, msg: dict[str, Any]) -> None:
        with self.lock:
            if self.sessions.get(session.client_id) is not session:
                raise ServiceError("Sitzung beendet")
            session.last_heartbeat = time.monotonic()
            if "ui_ready" in msg:
                session.ui_ready = bool(msg.get("ui_ready"))
            if "audio_ready" in msg:
                session.audio_ready = bool(msg.get("audio_ready"))
            candidate = copy.deepcopy(self.data)
            if session.client_id in candidate["clients"]:
                candidate["clients"][session.client_id]["last_seen"] = utcnow()
                try:
                    self._commit(candidate)
                except StorageError:
                    LOG.error("Heartbeat konnte nicht gespeichert werden")
            session.post({"type": "heartbeat_ack", "server_time": utcnow()})
            if self._recompute_locked(persist_events=True):
                self.data["revision"] += 1
                try:
                    self._commit(copy.deepcopy(self.data))
                except StorageError:
                    pass
                self.publish()

    def _delivered(self, session: Session, msg: dict[str, Any]) -> None:
        alarm_id = msg.get("alarm_id")
        with self.lock:
            if self.sessions.get(session.client_id) is not session:
                raise ServiceError("Sitzung beendet")
            if not isinstance(alarm_id, str) or alarm_id not in self.data["active"]:
                return
            alarm = self.data["active"][alarm_id]
            delivered = list(alarm.get("delivered_by") or [])
            if session.client_id in delivered:
                return
            candidate = copy.deepcopy(self.data)
            candidate["active"][alarm_id].setdefault("delivered_by", []).append(session.client_id)
            try:
                self._commit(candidate)
            except StorageError:
                return
            self.data["revision"] += 1
            try:
                self._commit(copy.deepcopy(self.data))
            except StorageError:
                pass
            self.publish()

    def _result(self, session: Session, request_id: str, ok: bool, message: str) -> None:
        session.post({"type": "result", "request_id": request_id, "ok": ok, "message": message})

    def _remember(self, candidate: dict[str, Any], request_id: str, payload: dict[str, Any]) -> None:
        processed = candidate.setdefault("processed", {})
        processed[request_id] = payload
        if len(processed) > MAX_PROCESSED:
            extra = list(processed.keys())[:-MAX_PROCESSED]
            for key in extra:
                processed.pop(key, None)

    def _origin_presence(self, source_id: str) -> str:
        client = self.data["clients"].get(source_id)
        if client is None:
            return "MISSING"
        for entry in self.config["roster"]:
            if room_key(entry["room"]) == room_key(client["room"]):
                return self._presence_for(entry)
        session = self.sessions.get(source_id)
        if session is None or session.closed.is_set() or self._age(session) > self.config["missing_after"]:
            return "MISSING"
        return "PRESENT"

    def _action(self, session: Session, msg: dict[str, Any], req: str) -> None:
        kind = msg.get("type")
        with self.lock:
            if self.sessions.get(session.client_id) is not session:
                raise ServiceError("Sitzung beendet")
            previous = self.data.get("processed", {}).get(req)
            if previous:
                self._result(session, req, bool(previous.get("ok")), str(previous.get("message")))
                return
            client = self.data["clients"][session.client_id]
            room = client["room"]
            role = self._client_role(client)
            candidate = copy.deepcopy(self.data)
            active = candidate["active"]
            alarm_id = msg.get("alarm_id")
            ok, message, changed = False, "Unbekannte Aktion", False
            if kind == "alarm":
                if req in self.data["active"] or any(item.get("id") == req for item in self.data["history"]):
                    ok, message = True, "Alarm bereits verarbeitet"
                elif len(active) >= MAX_ALARMS:
                    message = "Alarm-Limit erreicht; sofort Ersatzalarmweg nutzen"
                elif any(item["source_id"] == session.client_id for item in active.values()):
                    message = "Von diesem Client ist bereits ein Alarm aktiv"
                else:
                    active[req] = {
                        "id": req,
                        "source_id": session.client_id,
                        "room": room,
                        "created_at": utcnow(),
                        "confirmations": [],
                        "delivered_by": [],
                    }
                    ok, message, changed = True, "Alarm am Server gespeichert", True
            elif kind in ("confirm", "ack"):
                alarm = active.get(alarm_id) if isinstance(alarm_id, str) else None
                if alarm is None:
                    message = "Alarm nicht mehr aktiv"
                elif kind == "confirm":
                    confirmations = alarm.setdefault("confirmations", [])
                    if any(item.get("client_id") == session.client_id for item in confirmations):
                        ok, message, changed = True, "Bestätigung bereits gespeichert; Alarm bleibt aktiv", False
                    else:
                        confirmations.append({
                            "client_id": session.client_id,
                            "room": room,
                            "role": role,
                            "at": utcnow(),
                        })
                        ok, message, changed = True, "Bestätigung gespeichert; Alarm bleibt aktiv", True
                else:
                    origin_ok = alarm["source_id"] == session.client_id
                    origin_presence = self._origin_presence(alarm["source_id"])
                    reception_ok = role == "empfang" and (
                        origin_presence in ("MISSING", "UNPAIRED") or bool(msg.get("takeover"))
                    )
                    if not origin_ok and not reception_ok:
                        if role == "empfang":
                            message = "Ursprung ist erreichbar; Übernahme nur mit bewusster Bestätigung"
                        else:
                            message = "Nur der auslösende Raum oder der Empfang darf den Alarm quittieren"
                    else:
                        alarm["cleared_at"] = utcnow()
                        alarm["cleared_by_room"] = room
                        alarm["cleared_by_role"] = role
                        alarm["cleared_takeover"] = bool(reception_ok and not origin_ok)
                        candidate["history"] = ([alarm] + candidate["history"])[:MAX_HISTORY]
                        del active[alarm_id]
                        ok, message, changed = True, "Alarm quittiert", True
            if changed:
                self._remember(candidate, req, {"ok": ok, "message": message, "kind": kind})
                self._append_event(candidate, kind, f"{room}: {req}")
                candidate["revision"] = int(self.data["revision"]) + 1
                try:
                    self._commit(candidate)
                except StorageError:
                    self._result(session, req, False, "Speicherfehler; Ersatzalarmweg nutzen")
                    self._recompute_locked(persist_events=False)
                    self.publish()
                    return
                self._recompute_locked(persist_events=True)
                self.publish()
                LOG.info("%s: %s", kind, room)
            elif ok:
                candidate = copy.deepcopy(self.data)
                self._remember(candidate, req, {"ok": ok, "message": message, "kind": kind})
                try:
                    self._commit(candidate)
                except StorageError:
                    pass
            self._result(session, req, ok, message)
