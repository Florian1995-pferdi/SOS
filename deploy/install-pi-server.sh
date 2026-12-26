#!/bin/bash
# Ein Schritt: PraxisNotruf-Server auf dem Raspberry Pi einrichten und starten.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="${PRAXISNOTRUF_PREFIX:-}"
OPT="${PREFIX}/opt/praxisnotruf"
ETC="${PREFIX}/etc/praxisnotruf"
DATA="${PREFIX}/var/lib/praxisnotruf"
UNIT_DIR="${PREFIX}/etc/systemd/system"

if [[ -z "$PREFIX" && "$(id -u)" -ne 0 ]]; then
  echo "Bitte mit sudo starten: sudo bash deploy/install-pi-server.sh"
  exit 1
fi

if [[ -z "$PREFIX" ]]; then
  if ! command -v python3 >/dev/null; then
    echo "Python 3 fehlt. Auf dem Pi: sudo apt-get update && sudo apt-get install -y python3 openssl"
    exit 1
  fi
  if ! command -v openssl >/dev/null; then
    apt-get update
    apt-get install -y openssl
  fi
  if ! id praxisnotruf >/dev/null 2>&1; then
    useradd --system --home /var/lib/praxisnotruf --shell /usr/sbin/nologin praxisnotruf
  fi
fi

mkdir -p "$OPT" "$ETC" "$DATA" "$UNIT_DIR"
rm -rf "$OPT/praxisnotruf"
cp -a "$ROOT/praxisnotruf" "$OPT/praxisnotruf"
if [[ ! -f "$ETC/config.json" ]]; then
  cp "$ROOT/deploy/config.example.json" "$ETC/config.json"
fi

UNIT="$UNIT_DIR/praxisnotruf.service"
if [[ -n "$PREFIX" ]]; then
  PYTHON="/usr/bin/python3"
  sed "s|/opt/praxisnotruf|$OPT|g; s|/etc/praxisnotruf|$ETC|g; s|/var/lib/praxisnotruf|$DATA|g" \
    "$ROOT/deploy/praxisnotruf.service" > "$UNIT"
else
  cp "$ROOT/deploy/praxisnotruf.service" "$UNIT"
  chown -R praxisnotruf:praxisnotruf "$DATA" "$ETC/config.json"
  chmod 750 "$DATA"
  chmod 600 "$ETC/config.json"
  systemctl daemon-reload
  systemctl enable --now praxisnotruf.service
  systemctl --no-pager --full status praxisnotruf.service || true
fi

echo
echo "PraxisNotruf-Server ist eingerichtet."
echo "Konfiguration: $ETC/config.json"
echo "Daten:         $DATA"
echo "Lageanzeige:   http://DIE-FESTE-IP-DES-PI:8080/"
echo "Passwort steht in der Konfiguration oder in $DATA/display_password.txt"
echo "Dem Server im Router eine feste Adresse geben (DHCP-Reservierung)."
