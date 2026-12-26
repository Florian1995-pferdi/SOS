"""TLS-Material und Fingerabdruck der Server-Identität."""
from __future__ import annotations

import hashlib
import ssl
import subprocess
from pathlib import Path

from praxisnotruf.store import restrict_file


def cert_fingerprint(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def ensure_server_cert(data_dir: Path, cert_path: str = "", key_path: str = "") -> tuple[Path, Path, str]:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    cert = Path(cert_path) if cert_path else data_dir / "server.crt"
    key = Path(key_path) if key_path else data_dir / "server.key"
    if not cert.exists() or not key.exists():
        if cert_path or key_path:
            raise FileNotFoundError("TLS-Zertifikat oder Schlüssel fehlt")
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "825",
                "-nodes", "-subj", "/CN=praxisnotruf.local",
                "-keyout", str(key), "-out", str(cert),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    restrict_file(key)
    restrict_file(cert, mode=0o644)
    der = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="utf-8"))
    return cert, key, cert_fingerprint(der)


def server_context(cert: Path, key: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert), str(key))
    return ctx


def client_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx
