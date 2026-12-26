@echo off
setlocal EnableExtensions
set "HERE=%~dp0"
set "HOME=%ProgramData%\PraxisNotruf\Server"
set "SERVER_EXE="
if exist "%HERE%Server\PraxisNotruf-Server\PraxisNotruf-Server.exe" set "SERVER_EXE=%HERE%Server\PraxisNotruf-Server\PraxisNotruf-Server.exe"
if not defined SERVER_EXE if exist "%HERE%..\..\release\PraxisNotruf-Windows\Server\PraxisNotruf-Server\PraxisNotruf-Server.exe" set "SERVER_EXE=%HERE%..\..\release\PraxisNotruf-Windows\Server\PraxisNotruf-Server\PraxisNotruf-Server.exe"
if not defined SERVER_EXE (
  echo Das Windows-Paket fehlt. Python muss nicht installiert werden.
  echo Bitte den Ordner PraxisNotruf-Windows verwenden und dort Install-Server.cmd als Administrator starten.
  exit /b 1
)

echo PraxisNotruf Windows-Server wird eingerichtet.
echo Ordner: %HOME%
if not exist "%HOME%" mkdir "%HOME%"
if not exist "%HOME%\data" mkdir "%HOME%\data"
if not exist "%HOME%\config.json" if exist "%HERE%config.example.json" copy /Y "%HERE%config.example.json" "%HOME%\config.json" >nul

set "START=%HERE%Start-Server.cmd"
if not exist "%START%" set "START=%SERVER_EXE%"

schtasks /Create /F /TN "PraxisNotruf-Server" /SC ONSTART /RL HIGHEST /TR "\"%START%\"" >nul
if errorlevel 1 (
  echo Autostart fuer alle Benutzer braucht Administratorrechte.
  echo Lege Autostart fuer den aktuellen Benutzer an.
  > "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PraxisNotruf-Server.cmd" echo @echo off
  >> "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PraxisNotruf-Server.cmd" echo call "%START%"
)

start "PraxisNotruf-Server" "%START%"
echo.
echo Server gestartet.
echo Lageanzeige: http://DIE-FESTE-IP-DIESES-PC:8080/
echo Passwort: %HOME%\data\display_password.txt  oder Eintrag display_password in %HOME%\config.json
echo Diesem PC im Router eine feste Adresse geben ^(DHCP-Reservierung^).
echo Nach einem Absturz startet Start-Server.cmd den Dienst neu. Nach einem Neustart des PC startet der Autostart.
endlocal
