@echo off
setlocal EnableExtensions
cd /d "%~dp0..\.."
set "ROOT=%CD%"
set "HOME=%ProgramData%\PraxisNotruf\Server"
echo PraxisNotruf Windows-Server wird eingerichtet.
echo Ordner: %HOME%

if not exist "%HOME%" mkdir "%HOME%"
if not exist "%HOME%\data" mkdir "%HOME%\data"
if not exist "%HOME%\config.json" copy /Y "%ROOT%\deploy\config.example.json" "%HOME%\config.json" >nul

set "PYOK="
if exist "%ROOT%\runtime\python.exe" set "PYOK=1"
where py >nul 2>nul && set "PYOK=1"
if not defined PYOK (
  echo Python fehlt. Lade die portable Laufzeit...
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ErrorActionPreference='Stop';" ^
    "$zip=Join-Path $env:TEMP 'praxisnotruf-python.zip';" ^
    "Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile $zip;" ^
    "New-Item -ItemType Directory -Force -Path '%ROOT%\runtime' | Out-Null;" ^
    "Expand-Archive -Force -Path $zip -DestinationPath '%ROOT%\runtime';" ^
    "$pth=Get-ChildItem '%ROOT%\runtime\python*._pth' | Select-Object -First 1;" ^
    "if ($pth) { Add-Content $pth.FullName '..' }"
  if not exist "%ROOT%\runtime\python.exe" (
    echo Die Laufzeit konnte nicht geladen werden. Internetverbindung pruefen oder Python 3.12 installieren.
    exit /b 1
  )
)

schtasks /Create /F /TN "PraxisNotruf-Server" /SC ONSTART /RL HIGHEST /TR "\"%ROOT%\deploy\windows\Start-Server.cmd\"" >nul
if errorlevel 1 (
  echo Autostart fuer alle Benutzer braucht Administratorrechte.
  echo Lege Autostart fuer den aktuellen Benutzer an.
  copy /Y "%ROOT%\deploy\windows\Start-Server.cmd" "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PraxisNotruf-Server.cmd" >nul
)

start "PraxisNotruf-Server" "%ROOT%\deploy\windows\Start-Server.cmd"
echo.
echo Server gestartet.
echo Lageanzeige: http://DIE-FESTE-IP-DIESES-PC:8080/
echo Passwort: %HOME%\data\display_password.txt  oder Eintrag display_password in %HOME%\config.json
echo Diesem PC im Router eine feste Adresse geben ^(DHCP-Reservierung^).
echo Nach einem Absturz startet Start-Server.cmd den Dienst neu. Nach einem Neustart des PC startet der Autostart.
endlocal
