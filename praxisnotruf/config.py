"""Konfiguration unter /etc/praxisnotruf bzw. einem Testpfad."""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from praxisnotruf.protocol import (
    CLIENT_OFFLINE_AFTER,
    HEARTBEAT_INTERVAL,
    HELLO_TIMEOUT,
    HTTP_PORT,
    MISSING_AFTER,
    PAIRING_TTL,
    STALE_AFTER,
    TCP_PORT,
    WATCH_INTERVAL,
    ROLES,
)
from praxisnotruf.paths import default_config_path, default_data_dir
from praxisnotruf.store import load_json, restrict_file

DEFAULT_CONFIG_PATH = default_config_path()
DEFAULT_DATA_DIR = default_data_dir()

EXAMPLE_CONFIG: dict[str, Any] = {
    "bind": "0.0.0.0",
    "tcp_port": TCP_PORT,
    "http_bind": "0.0.0.0",
    "http_port": HTTP_PORT,
    "display_password": "",
    "tls_enabled": True,
    "tls_cert": "",
    "tls_key": "",
    "mdns_enabled": True,
    "heartbeat_interval": HEARTBEAT_INTERVAL,
    "stale_after": STALE_AFTER,
    "missing_after": MISSING_AFTER,
    "client_offline_after": CLIENT_OFFLINE_AFTER,
    "hello_timeout": HELLO_TIMEOUT,
    "watch_interval": WATCH_INTERVAL,
    "pairing_ttl": PAIRING_TTL,
    "require_audio_ready": True,
    "roster": [
        {"room": "Empfang", "role": "empfang", "required": True},
        {"room": "Behandlung 1", "role": "arbeitsplatz", "required": True},
        {"room": "Behandlung 2", "role": "arbeitsplatz", "required": True},
        {"room": "Labor", "role": "arbeitsplatz", "required": True},
    ],
}


class ConfigError(ValueError):
    pass


def _as_float(data: dict[str, Any], key: str, default: float) -> float:
    value = data.get(key, default)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Ungültiger Wert für {key}") from exc
    if number <= 0:
        raise ConfigError(f"{key} muss größer als 0 sein")
    return number


def normalize_room(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:60]


def room_key(value: str) -> str:
    return normalize_room(value).casefold()


def validate_roster(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError("Sollbestand fehlt oder ist leer")
    roster: list[dict[str, Any]] = []
    seen: set[str] = set()
    reception = 0
    for item in raw:
        if not isinstance(item, dict):
            raise ConfigError("Soll-Eintrag muss ein Objekt sein")
        room = normalize_room(item.get("room"))
        role = item.get("role", "arbeitsplatz")
        required = item.get("required", True)
        if not room:
            raise ConfigError("Raumname im Sollbestand fehlt")
        if role not in ROLES:
            raise ConfigError(f"Unbekannte Rolle für {room}")
        if not isinstance(required, bool):
            raise ConfigError(f"Pflichtkennzeichen für {room} muss wahr oder falsch sein")
        key = room_key(room)
        if key in seen:
            raise ConfigError(f"Raumname doppelt im Sollbestand: {room}")
        seen.add(key)
        if role == "empfang":
            reception += 1
        roster.append({"room": room, "role": role, "required": required})
    if reception < 1:
        raise ConfigError("Mindestens ein Raum mit Rolle empfang ist nötig")
    return roster


def load_config(path: Path | None = None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    data = deepcopy(EXAMPLE_CONFIG)
    if path is not None:
        path = Path(path)
        if not path.exists():
            raise ConfigError(f"Konfiguration nicht gefunden: {path}")
        loaded = load_json(path)
        if not isinstance(loaded, dict):
            raise ConfigError("Konfiguration muss ein Objekt sein")
        data.update(loaded)
    if overrides:
        data.update({k: v for k, v in overrides.items() if v is not None})
    data["roster"] = validate_roster(data.get("roster"))
    data["bind"] = str(data.get("bind") or "0.0.0.0")
    data["http_bind"] = str(data.get("http_bind") or "127.0.0.1")
    data["tcp_port"] = int(data.get("tcp_port", TCP_PORT))
    data["http_port"] = int(data.get("http_port", HTTP_PORT))
    data["heartbeat_interval"] = _as_float(data, "heartbeat_interval", HEARTBEAT_INTERVAL)
    data["stale_after"] = _as_float(data, "stale_after", STALE_AFTER)
    data["missing_after"] = _as_float(data, "missing_after", MISSING_AFTER)
    data["client_offline_after"] = _as_float(data, "client_offline_after", CLIENT_OFFLINE_AFTER)
    data["hello_timeout"] = _as_float(data, "hello_timeout", HELLO_TIMEOUT)
    data["watch_interval"] = _as_float(data, "watch_interval", WATCH_INTERVAL)
    data["pairing_ttl"] = int(_as_float(data, "pairing_ttl", PAIRING_TTL))
    data["require_audio_ready"] = bool(data.get("require_audio_ready", True))
    password = data.get("display_password") or ""
    if not isinstance(password, str):
        raise ConfigError("display_password muss Text sein")
    data["display_password"] = password
    data["tls_enabled"] = bool(data.get("tls_enabled", True))
    data["tls_cert"] = str(data.get("tls_cert") or "")
    data["tls_key"] = str(data.get("tls_key") or "")
    data["mdns_enabled"] = bool(data.get("mdns_enabled", True))
    if data["stale_after"] >= data["missing_after"]:
        raise ConfigError("stale_after muss kleiner als missing_after sein")
    return data


def write_example_config(path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(EXAMPLE_CONFIG, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    restrict_file(path)
