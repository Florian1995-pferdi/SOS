@echo off
setlocal EnableExtensions
set "HERE=%~dp0"
set "HOME=%ProgramData%\PraxisNotruf\Server"
if not exist "%HOME%" mkdir "%HOME%"
if not exist "%HOME%\data" mkdir "%HOME%\data"
set "SERVER_EXE="
if exist "%HERE%Server\PraxisNotruf-Server\PraxisNotruf-Server.exe" set "SERVER_EXE=%HERE%Server\PraxisNotruf-Server\PraxisNotruf-Server.exe"
if not defined SERVER_EXE if exist "%HERE%PraxisNotruf-Server.exe" set "SERVER_EXE=%HERE%PraxisNotruf-Server.exe"
if not defined SERVER_EXE (
  echo PraxisNotruf-Server.exe fehlt.
  exit /b 1
)
:loop
"%SERVER_EXE%" serve --config "%HOME%\config.json" --data-dir "%HOME%\data"
echo Server beendet. Neustart in 3 Sekunden.
timeout /t 3 /nobreak >nul
goto loop
