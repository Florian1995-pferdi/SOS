@echo off
setlocal
cd /d "%~dp0..\.."
set "ROOT=%CD%"
echo PraxisNotruf Windows-Client wird eingerichtet.

py -3 -c "import tkinter" >nul 2>nul
if errorlevel 1 (
  echo Python 3 mit Tkinter fehlt.
  echo Bitte Python 3.12 von https://www.python.org/downloads/windows/ installieren.
  echo Bei der Installation "tcl/tk and IDLE" anhaken, danach dieses Skript erneut starten.
  exit /b 1
)

set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PraxisNotruf-Client.cmd"
> "%STARTUP%" echo @echo off
>> "%STARTUP%" echo set "PYTHONPATH=%ROOT%"
>> "%STARTUP%" echo cd /d "%ROOT%"
>> "%STARTUP%" echo py -3 -m praxisnotruf.client

start "PraxisNotruf" "%ROOT%\deploy\windows\Start-Client.cmd"
echo.
echo Client gestartet und Autostart fuer diesen Windows-Benutzer angelegt.
echo In den Einstellungen die feste Serveradresse eintragen, Raum waehlen, Kopplungscode eingeben.
echo Der Client startet erst nach der Windows-Anmeldung.
endlocal
