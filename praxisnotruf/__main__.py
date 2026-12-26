"""Start des Pi-Alarmdienstes und Hilfsbefehle."""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from logging.handlers import RotatingFileHandler
from pathlib import Path

from praxisnotruf.backup import backup_state, restore_state
from praxisnotruf.config import (
    ConfigError,
    load_config,
    write_example_config,
)
from praxisnotruf.paths import default_config_path, default_data_dir
from praxisnotruf.server import Runtime
from praxisnotruf.service import StorageError


def setup_logging(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    log_path = data_dir / "praxisnotruf.log"
    handler = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler, logging.StreamHandler(sys.stderr)],
        format="%(asctime)s %(levelname)s %(message)s",
    )


def cmd_serve(args: argparse.Namespace) -> int:
    config_path = Path(args.config) if args.config else default_config_path()
    data_dir = Path(args.data_dir) if args.data_dir else default_data_dir()
    if not config_path.exists():
        if args.config:
            print(f"Start abgelehnt: Konfiguration fehlt: {config_path}", file=sys.stderr)
            return 2
        write_example_config(config_path)
        print(f"Beispielkonfiguration angelegt: {config_path}", flush=True)
    try:
        overrides = {
            "bind": args.bind,
            "tcp_port": args.tcp_port,
            "http_bind": args.http_bind,
            "http_port": args.http_port,
        }
        if args.roster:
            overrides["roster"] = json.loads(Path(args.roster).read_text(encoding="utf-8"))
        config = load_config(config_path, overrides=overrides)
    except (ConfigError, OSError, ValueError) as exc:
        print(f"Start abgelehnt: {exc}", file=sys.stderr)
        return 2
    setup_logging(data_dir)
    try:
        runtime = Runtime(data_dir, config)
    except StorageError as exc:
        logging.exception("Start wegen Zustandsfehler abgelehnt")
        print(f"Start abgelehnt: {exc}", file=sys.stderr)
        return 3
    runtime.start()

    def _stop(_signum, _frame):
        runtime._stop.set()

    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _stop)
    host = "127.0.0.1" if config["http_bind"] in ("0.0.0.0", "::") else config["http_bind"]
    print(
        f"PraxisNotruf läuft. Lageanzeige: http://{host}:{runtime.http_port}/  Health: /health",
        flush=True,
    )
    if runtime.fingerprint:
        print(f"TLS aktiv. Fingerabdruck: {runtime.fingerprint}", flush=True)
    if not (config.get("display_password") or "").strip():
        print(f"Anzeigepasswort liegt in {data_dir / 'display_password.txt'}", flush=True)
    try:
        while not runtime._stop.wait(1):
            pass
    finally:
        runtime.stop()
    return 0


def cmd_init_config(args: argparse.Namespace) -> int:
    path = Path(args.config or default_config_path())
    if path.exists() and not args.force:
        print(f"Konfiguration existiert bereits: {path}", file=sys.stderr)
        return 1
    write_example_config(path)
    print(f"Beispielkonfiguration geschrieben: {path}")
    return 0


def cmd_pair(args: argparse.Namespace) -> int:
    password = args.password
    if not password and args.data_dir:
        note = Path(args.data_dir) / "display_password.txt"
        if note.exists():
            password = note.read_text(encoding="utf-8").strip()
    if not password:
        print("Anzeigepasswort fehlt. --password oder --data-dir angeben.", file=sys.stderr)
        return 1
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    login = urllib.request.Request(
        f"http://{args.http_bind}:{args.http_port}/login",
        data=json.dumps({"password": password}).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        opener.open(login, timeout=5).read()
        request = urllib.request.Request(
            f"http://{args.http_bind}:{args.http_port}/pair",
            data=json.dumps({"room": args.room}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with opener.open(request, timeout=5) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(exc.read().decode("utf-8"), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Dienst nicht erreichbar: {exc}", file=sys.stderr)
        return 1
    print(f"Raum: {body['room']}")
    print(f"Kopplungscode: {body['pairing_code']}")
    print(f"Gültig für {body['expires_in']} Sekunden, einmal verwendbar.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PraxisNotruf Alarmdienst")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="Alarmdienst starten")
    serve.add_argument("--config", help="Pfad zur Konfiguration")
    serve.add_argument("--data-dir", help="Zustandsverzeichnis")
    serve.add_argument("--bind")
    serve.add_argument("--tcp-port", type=int)
    serve.add_argument("--http-bind")
    serve.add_argument("--http-port", type=int)
    serve.add_argument("--roster", help="JSON-Datei mit Sollbestand, überschreibt die Konfiguration")
    serve.set_defaults(func=cmd_serve)

    init = sub.add_parser("init-config", help="Beispielkonfiguration schreiben")
    init.add_argument("--config")
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=cmd_init_config)

    pair = sub.add_parser("pair", help="Kurzlebigen Kopplungscode lokal erzeugen")
    pair.add_argument("--room", required=True)
    pair.add_argument("--http-bind", default="127.0.0.1")
    pair.add_argument("--http-port", type=int, default=8080)
    pair.add_argument("--password")
    pair.add_argument("--data-dir")
    pair.set_defaults(func=cmd_pair)

    backup = sub.add_parser("backup", help="Zustand und Sollbestand sichern")
    backup.add_argument("--config", default=str(default_config_path()))
    backup.add_argument("--data-dir", default=str(default_data_dir()))
    backup.add_argument("--out", required=True)
    backup.set_defaults(func=cmd_backup)

    restore = sub.add_parser("restore", help="Zustand und Sollbestand wiederherstellen")
    restore.add_argument("--config", default=str(default_config_path()))
    restore.add_argument("--data-dir", default=str(default_data_dir()))
    restore.add_argument("--from-dir", required=True)
    restore.set_defaults(func=cmd_restore)
    return parser


def cmd_backup(args: argparse.Namespace) -> int:
    folder = backup_state(Path(args.data_dir), Path(args.config), Path(args.out))
    print(f"Sicherung geschrieben: {folder}")
    print("Sicherung nicht offen im Netz ablegen.")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    restore_state(Path(args.data_dir), Path(args.config), Path(args.from_dir))
    print("Wiederherstellung abgeschlossen. Dienst neu starten.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if not argv and getattr(sys, "frozen", False):
        argv = ["serve"]
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
