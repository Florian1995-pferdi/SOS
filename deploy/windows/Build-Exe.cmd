@echo off
REM Optional: auf einem Windows-PC mit Python und PyInstaller eine EXE bauen.
cd /d "%~dp0..\.."
py -3 -m pip install pyinstaller
py -3 -m PyInstaller --noconfirm --clean --name PraxisNotruf-Server --console praxisnotruf\__main__.py
py -3 -m PyInstaller --noconfirm --clean --name PraxisNotruf-Client --windowed praxisnotruf\client.py
echo Fertig. Die EXE-Dateien liegen unter dist\
echo Der Server braucht trotzdem den Ordner ProgramData\PraxisNotruf\Server.
