@echo off
setlocal
set "ROOT=%~dp0..\.."
set "PYTHONPATH=%ROOT%"
cd /d "%ROOT%"
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3 mit Tkinter fehlt. Zuerst Install-Client.cmd ausfuehren.
  exit /b 1
)
py -3 -m praxisnotruf.client
