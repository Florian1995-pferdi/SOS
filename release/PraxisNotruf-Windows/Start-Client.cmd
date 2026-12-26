@echo off
setlocal EnableExtensions
set "HERE=%~dp0"
set "CLIENT_EXE="
if exist "%HERE%Client\PraxisNotruf-Client\PraxisNotruf-Client.exe" set "CLIENT_EXE=%HERE%Client\PraxisNotruf-Client\PraxisNotruf-Client.exe"
if not defined CLIENT_EXE (
  echo PraxisNotruf-Client.exe fehlt.
  exit /b 1
)
start "" "%CLIENT_EXE%"
