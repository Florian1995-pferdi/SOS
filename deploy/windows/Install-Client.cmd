@echo off
setlocal EnableExtensions
set "HERE=%~dp0"
set "CLIENT_EXE="
if exist "%HERE%Client\PraxisNotruf-Client\PraxisNotruf-Client.exe" set "CLIENT_EXE=%HERE%Client\PraxisNotruf-Client\PraxisNotruf-Client.exe"
if not defined CLIENT_EXE if exist "%HERE%..\..\release\PraxisNotruf-Windows\Client\PraxisNotruf-Client\PraxisNotruf-Client.exe" set "CLIENT_EXE=%HERE%..\..\release\PraxisNotruf-Windows\Client\PraxisNotruf-Client\PraxisNotruf-Client.exe"
if not defined CLIENT_EXE (
  echo Das Windows-Paket fehlt. Python muss nicht installiert werden.
  echo Bitte den Ordner PraxisNotruf-Windows verwenden und dort Install-Client.cmd starten.
  exit /b 1
)

for %%I in ("%CLIENT_EXE%") do set "CLIENT_DIR=%%~dpI"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PraxisNotruf-Client.cmd"
> "%STARTUP%" echo @echo off
>> "%STARTUP%" echo start "" "%CLIENT_EXE%"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$desktop=[Environment]::GetFolderPath('Desktop');" ^
  "$shell=New-Object -ComObject WScript.Shell;" ^
  "$lnk=$shell.CreateShortcut((Join-Path $desktop 'PraxisNotruf.lnk'));" ^
  "$lnk.TargetPath='%CLIENT_EXE%';" ^
  "$lnk.WorkingDirectory='%CLIENT_DIR%';" ^
  "$lnk.WindowStyle=1;" ^
  "$lnk.Description='PraxisNotruf Client';" ^
  "$lnk.Save()"

start "" "%CLIENT_EXE%"
echo.
echo Client gestartet.
echo Verknuepfung auf dem Desktop: PraxisNotruf
echo Autostart fuer diesen Windows-Benutzer bleibt erhalten.
echo In den Einstellungen die feste Serveradresse eintragen, Raum waehlen, Kopplungscode eingeben.
echo Die Alarmtasten stehen unten auf der Konsole. Standard ist F1+F10.
echo Der Client startet erst nach der Windows-Anmeldung.
endlocal
