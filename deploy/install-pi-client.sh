#!/bin/bash
# Ein Schritt: PraxisNotruf-Client auf einem Raspberry Pi mit Bildschirm einrichten.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="${PRAXISNOTRUF_PREFIX:-}"
OPT="${PREFIX}/opt/praxisnotruf"
TARGET_USER="${SUDO_USER:-${USER:-pi}}"
HOME_DIR="$(getent passwd "$TARGET_USER" 2>/dev/null | cut -d: -f6 || true)"
if [[ -z "$HOME_DIR" ]]; then
  HOME_DIR="${HOME:-/home/pi}"
fi
AUTOSTART="${PREFIX}${HOME_DIR}/.config/autostart"
BIN="${PREFIX}/usr/local/bin/praxisnotruf-client"

if [[ -z "$PREFIX" && "$(id -u)" -ne 0 ]]; then
  echo "Bitte mit sudo starten: sudo bash deploy/install-pi-client.sh"
  exit 1
fi

if [[ -z "$PREFIX" ]]; then
  apt-get update
  apt-get install -y python3 python3-tk alsa-utils
fi

mkdir -p "$OPT" "$(dirname "$BIN")" "$AUTOSTART"
rm -rf "$OPT/praxisnotruf"
cp -a "$ROOT/praxisnotruf" "$OPT/praxisnotruf"

cat > "$BIN" <<EOF
#!/bin/bash
export PYTHONPATH="$OPT"
cd "$OPT"
exec /usr/bin/python3 -m praxisnotruf.client
EOF
chmod 755 "$BIN"

cat > "$AUTOSTART/praxisnotruf-client.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PraxisNotruf
Comment=PraxisNotruf Client
Exec=$BIN
X-GNOME-Autostart-enabled=true
EOF

if [[ -z "$PREFIX" ]]; then
  chown -R "$TARGET_USER:$TARGET_USER" "$AUTOSTART" || true
fi

echo
echo "PraxisNotruf-Client ist eingerichtet."
echo "Start: praxisnotruf-client"
echo "In den Einstellungen die feste Serveradresse eintragen, Raum wählen, Kopplungscode eingeben."
echo "Der Client startet nach der Anmeldung am Pi-Desktop, nicht vorher."
