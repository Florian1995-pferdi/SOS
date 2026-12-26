@echo off
REM Auf einem Windows-PC mit Python 3.12 inklusive Tkinter das selbststaendige Paket bauen.
setlocal EnableExtensions
cd /d "%~dp0..\.."
py -3 -c "import tkinter"
if errorlevel 1 (
  echo Python 3 mit Tkinter fehlt. Nur zum Bauen noetig, nicht zum spaeteren Betrieb.
  exit /b 1
)
py -3 -m pip install pyinstaller
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
py -3 -m PyInstaller --noconfirm --clean --onedir --name PraxisNotruf-Server --console --paths . praxisnotruf\__main__.py
if errorlevel 1 exit /b 1
py -3 -m PyInstaller --noconfirm --clean --onedir --name PraxisNotruf-Client --windowed --paths . --hidden-import tkinter --hidden-import winsound praxisnotruf\client.py
if errorlevel 1 exit /b 1
set "OUT=release\PraxisNotruf-Windows"
if exist "%OUT%" rmdir /s /q "%OUT%"
mkdir "%OUT%\Server"
mkdir "%OUT%\Client"
xcopy /E /I /Y dist\PraxisNotruf-Server "%OUT%\Server\PraxisNotruf-Server" >nul
xcopy /E /I /Y dist\PraxisNotruf-Client "%OUT%\Client\PraxisNotruf-Client" >nul
copy /Y deploy\windows\Install-Server.cmd "%OUT%\Install-Server.cmd" >nul
copy /Y deploy\windows\Install-Client.cmd "%OUT%\Install-Client.cmd" >nul
copy /Y deploy\windows\Start-Server.cmd "%OUT%\Start-Server.cmd" >nul
copy /Y deploy\windows\Start-Client.cmd "%OUT%\Start-Client.cmd" >nul
copy /Y deploy\config.example.json "%OUT%\config.example.json" >nul
copy /Y deploy\windows\LIESMICH.txt "%OUT%\LIESMICH.txt" >nul
echo Fertig. Das Paket liegt unter %OUT%
echo Python ist darin enthalten. Auf dem Zielrechner nichts extra installieren.
