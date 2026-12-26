#!/bin/bash
# Baut das Windows-Paket. Auf Linux nur mit Wine und einer Windows-Python-Installation.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/release/PraxisNotruf-Windows"
WORK="${PRAXISNOTRUF_WINBUILD:-/tmp/praxis-winbuild}"
PYINSTALLER=(python3 -m PyInstaller)

if [[ "${OS:-}" == "Windows_NT" ]]; then
  cmd.exe /c "deploy\\windows\\Build-Exe.cmd"
  exit $?
fi

if ! command -v wine >/dev/null 2>&1; then
  echo "Wine fehlt. Windows-EXE kann auf diesem Rechner nicht erzeugt werden."
  exit 2
fi

export WINEPREFIX="${WINEPREFIX:-$WORK/wineprefix}"
export WINEDEBUG="${WINEDEBUG:--all}"
mkdir -p "$WORK"
wineboot --init >/dev/null

WINPY="$WINEPREFIX/drive_c/Python312/python.exe"
if [[ ! -f "$WINPY" ]]; then
  INSTALLER="$WORK/python-3.12.8-amd64.exe"
  if [[ ! -f "$INSTALLER" ]]; then
    curl -fsSL -o "$INSTALLER" https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe
  fi
  wine "$INSTALLER" /quiet InstallAllUsers=1 TargetDir='C:\Python312' Include_tcltk=1 Include_pip=1 Include_test=0 PrependPath=1
fi

wine "$WINPY" -c "import tkinter, sys; print(sys.version)"
wine "$WINPY" -m pip install --upgrade pip pyinstaller
cd "$ROOT"
wine "$WINPY" -m PyInstaller --noconfirm --clean --onedir --name PraxisNotruf-Server --console --paths . praxisnotruf/__main__.py
wine "$WINPY" -m PyInstaller --noconfirm --clean --onedir --name PraxisNotruf-Client --windowed --paths . --hidden-import tkinter --hidden-import winsound praxisnotruf/client.py

rm -rf "$OUT"
mkdir -p "$OUT/Server" "$OUT/Client"
cp -a "$ROOT/dist/PraxisNotruf-Server" "$OUT/Server/PraxisNotruf-Server"
cp -a "$ROOT/dist/PraxisNotruf-Client" "$OUT/Client/PraxisNotruf-Client"
cp deploy/windows/Install-Server.cmd deploy/windows/Install-Client.cmd deploy/windows/Start-Server.cmd deploy/windows/Start-Client.cmd deploy/windows/LIESMICH.txt "$OUT/"
cp deploy/config.example.json "$OUT/"
# Wine legt die EXE oft ohne Ausfuehrungsbit ab. Der Inhalt bleibt eine Windows-Datei.
test -f "$OUT/Server/PraxisNotruf-Server/PraxisNotruf-Server.exe"
test -f "$OUT/Client/PraxisNotruf-Client/PraxisNotruf-Client.exe"
python3 - <<PY
from pathlib import Path
for path in [
    Path("$OUT/Server/PraxisNotruf-Server/PraxisNotruf-Server.exe"),
    Path("$OUT/Client/PraxisNotruf-Client/PraxisNotruf-Client.exe"),
]:
    data = path.read_bytes()[:2]
    if data != b"MZ":
        raise SystemExit(f"keine Windows-EXE: {path}")
    print(path, path.stat().st_size)
PY
echo "Paket: $OUT"
