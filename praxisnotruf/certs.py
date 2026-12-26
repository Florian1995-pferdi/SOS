"""Selbstsigniertes Serverzertifikat, mit OpenSSL oder ohne Zusatzprogramm."""
from __future__ import annotations

import datetime
import hashlib
import secrets
import shutil
import subprocess
from pathlib import Path


def generate_self_signed(cert_path: Path, key_path: Path, common_name: str = "praxisnotruf.local") -> None:
    cert_path = Path(cert_path)
    key_path = Path(key_path)
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    openssl = shutil.which("openssl")
    if openssl:
        subprocess.run(
            [
                openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "825",
                "-nodes", "-subj", f"/CN={common_name}",
                "-keyout", str(key_path), "-out", str(cert_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    key_pem, cert_pem = _pure_self_signed(common_name)
    key_path.write_text(key_pem, encoding="ascii")
    cert_path.write_text(cert_pem, encoding="ascii")


def _pure_self_signed(common_name: str) -> tuple[str, str]:
    n, e, d, p, q = _rsa_key()
    key_der = _seq(
        _int(0),
        _int(n),
        _int(e),
        _int(d),
        _int(p),
        _int(q),
        _int(d % (p - 1)),
        _int(d % (q - 1)),
        _int(pow(q, -1, p)),
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    tbs = _seq(
        _explicit(0, _int(2)),
        _int(secrets.randbits(64) or 1),
        _seq(_oid("1.2.840.113549.1.1.11"), _null()),
        _name(common_name),
        _seq(_time(now - datetime.timedelta(days=1)), _time(now + datetime.timedelta(days=825))),
        _name(common_name),
        _seq(
            _seq(_oid("1.2.840.113549.1.1.1"), _null()),
            _bitstring(_seq(_int(n), _int(e))),
        ),
    )
    signature = _rsa_sign(tbs, n, d)
    cert_der = _seq(tbs, _seq(_oid("1.2.840.113549.1.1.11"), _null()), _bitstring(signature))
    return _pem("RSA PRIVATE KEY", key_der), _pem("CERTIFICATE", cert_der)


def _rsa_key() -> tuple[int, int, int, int, int]:
    e = 65537
    while True:
        p = _prime(1024)
        q = _prime(1024)
        if p == q:
            continue
        phi = (p - 1) * (q - 1)
        if phi % e == 0:
            continue
        n = p * q
        d = pow(e, -1, phi)
        return n, e, d, p, q


def _prime(bits: int) -> int:
    while True:
        candidate = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if _is_prime(candidate):
            return candidate


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    for small in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31):
        if n == small:
            return True
        if n % small == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(8):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _rsa_sign(message: bytes, n: int, d: int) -> bytes:
    digest = hashlib.sha256(message).digest()
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + digest
    size = (n.bit_length() + 7) // 8
    pad_len = size - len(digest_info) - 3
    encoded = b"\x00\x01" + (b"\xff" * pad_len) + b"\x00" + digest_info
    signature = pow(int.from_bytes(encoded, "big"), d, n)
    return signature.to_bytes(size, "big")


def _pem(label: str, der: bytes) -> str:
    import base64

    body = base64.encodebytes(der).decode("ascii")
    return f"-----BEGIN {label}-----\n{body}-----END {label}-----\n"


def _len(n: int) -> bytes:
    if n < 128:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _tlv(tag: int, body: bytes) -> bytes:
    return bytes([tag]) + _len(len(body)) + body


def _int(value: int) -> bytes:
    if value == 0:
        raw = b"\x00"
    else:
        raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
        if raw[0] & 0x80:
            raw = b"\x00" + raw
    return _tlv(0x02, raw)


def _seq(*parts: bytes) -> bytes:
    return _tlv(0x30, b"".join(parts))


def _null() -> bytes:
    return b"\x05\x00"


def _oid(text: str) -> bytes:
    parts = [int(item) for item in text.split(".")]
    body = bytes([40 * parts[0] + parts[1]])
    for part in parts[2:]:
        stack = [part & 0x7F]
        part >>= 7
        while part:
            stack.append(0x80 | (part & 0x7F))
            part >>= 7
        body += bytes(reversed(stack))
    return _tlv(0x06, body)


def _bitstring(data: bytes) -> bytes:
    return _tlv(0x03, b"\x00" + data)


def _explicit(index: int, body: bytes) -> bytes:
    return _tlv(0xA0 | index, body)


def _utf8(text: str) -> bytes:
    return _tlv(0x0C, text.encode("utf-8"))


def _name(common_name: str) -> bytes:
    return _seq(_tlv(0x31, _seq(_oid("2.5.4.3"), _utf8(common_name))))


def _time(stamp: datetime.datetime) -> bytes:
    text = stamp.strftime("%y%m%d%H%M%SZ")
    return _tlv(0x17, text.encode("ascii"))
