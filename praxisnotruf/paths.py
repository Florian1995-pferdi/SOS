"""Klare Standardpfade für Pi, Linux und Windows."""
from __future__ import annotations

import os
from pathlib import Path


def windows_server_home() -> Path:
    base = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
    return base / "PraxisNotruf" / "Server"


def default_config_path() -> Path:
    override = os.environ.get("PRAXISNOTRUF_CONFIG")
    if override:
        return Path(override)
    if os.name == "nt":
        return windows_server_home() / "config.json"
    return Path("/etc/praxisnotruf/config.json")


def default_data_dir() -> Path:
    override = os.environ.get("PRAXISNOTRUF_DATA")
    if override:
        return Path(override)
    if os.name == "nt":
        return windows_server_home() / "data"
    return Path("/var/lib/praxisnotruf")


def client_home() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    path = base / "PraxisNotruf" / "Client"
    path.mkdir(parents=True, exist_ok=True)
    return path
