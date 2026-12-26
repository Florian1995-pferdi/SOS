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

desktop_dir() {
  local configured=""
  if [[ -f "$HOME_DIR/.config/user-dirs.dirs" ]]; then
    configured="$(sed -n 's/^XDG_DESKTOP_DIR="\(.*\)"/\1/p' "$HOME_DIR/.config/user-dirs.dirs" | tail -n 1)"
    configured="${configured/#\$HOME/$HOME_DIR}"
  fi
  if [[ -n "$configured" ]]; then
    echo "$configured"
  elif [[ -d "$HOME_DIR/Schreibtisch" ]]; then
    echo "$HOME_DIR/Schreibtisch"
  else
    echo "$HOME_DIR/Desktop"
  fi
}

DESKTOP="$(desktop_dir)"
DESKTOP_PATH="${PREFIX}${DESKTOP}"

if [[ -z "$PREFIX" && "$(id -u)" -ne 0 ]]; then
  echo "Bitte mit sudo starten: sudo bash deploy/install-pi-client.sh"
  exit 1
fi

if [[ -z "$PREFIX" ]]; then
  apt-get update
  apt-get install -y python3 python3-tk alsa-utils
  usermod -aG input "$TARGET_USER" || true
fi

mkdir -p "$OPT" "$(dirname "$BIN")" "$AUTOSTART" "$DESKTOP_PATH"
rm -rf "$OPT/praxisnotruf"
cp -a "$ROOT/praxisnotruf" "$OPT/praxisnotruf"

cat > "$BIN" <<EOF
#!/bin/bash
export PYTHONPATH="$OPT"
cd "$OPT"
exec /usr/bin/python3 -m praxisnotruf.client
EOF
chmod 755 "$BIN"

write_desktop() {
  local target="$1"
  cat > "$target" <<EOF
[Desktop Entry]
Type=Application
Name=PraxisNotruf
Comment=PraxisNotruf Client
Exec=$BIN
Terminal=false
Categories=Utility;
EOF
  chmod 755 "$target"
}

write_desktop "$AUTOSTART/praxisnotruf-client.desktop"
write_desktop "$DESKTOP_PATH/PraxisNotruf.desktop"
if [[ -z "$PREFIX" ]]; then
  chown -R "$TARGET_USER:$TARGET_USER" "$AUTOSTART" "$DESKTOP_PATH" || true
  # Desktop-Datei als vertrauenswürdig markieren, sonst startet der Pi sie nicht per Doppelklick.
  if command -v gio >/dev/null 2>&1; then
    sudo -u "$TARGET_USER" gio set "$DESKTOP/PraxisNotruf.desktop" metadata::trusted true 2>/dev/null || true
  fi
fi

echo
echo "PraxisNotruf-Client ist eingerichtet."
echo "Verknüpfung auf dem Desktop: $DESKTOP/PraxisNotruf.desktop"
echo "Start: praxisnotruf-client"
echo "In den Einstellungen die feste Serveradresse eintragen, Raum wählen, Kopplungscode eingeben."
echo "Der Client startet nach der Anmeldung am Pi-Desktop, nicht vorher."
echo "Die Alarmtasten funktionieren auch bei minimiertem Fenster. Dafür einmal neu anmelden, damit die Tastatur im Hintergrund gelesen werden darf."
