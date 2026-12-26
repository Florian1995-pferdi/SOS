@echo off
REM Login-Autostart für den aktuellen Windows-Benutzer. Kein Start vor der Anmeldung.
set TARGET=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PraxisNotruf-Client.cmd
> "%TARGET%" echo @echo off
>> "%TARGET%" echo cd /d "%~dp0.."
>> "%TARGET%" echo py -3.12 -m praxisnotruf.client
echo Autostart angelegt: %TARGET%
